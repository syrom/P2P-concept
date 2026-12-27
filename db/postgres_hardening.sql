-- PostgreSQL-only controls on top of core.sql: append-only tables, hash chain,
-- database roles, row-level security and indexes. Idempotence is handled by the migration tool.

-- 1. Hash-chained event log -------------------------------------------------
-- Writers call append_event(); the function serialises appends before reading the chain head,
-- otherwise two concurrent sessions could fork the chain. Only the worker may name the actor.
-- Sessions of persons call append_my_event(), section 6, which takes the actor from the sign-in.
CREATE FUNCTION event_hash(p_seq BIGINT, p_at TIMESTAMP, p_actor TEXT, p_role TEXT, p_action TEXT,
                           p_txn TEXT, p_doc TEXT, p_process TEXT, p_node TEXT, p_detail TEXT, p_prev TEXT)
RETURNS TEXT LANGUAGE sql IMMUTABLE AS $$
  SELECT encode(sha256(convert_to(jsonb_build_array(
    'p2p.event.v1', p_seq, to_char(p_at, 'YYYY-MM-DD"T"HH24:MI:SS.US'), p_actor, p_role, p_action,
    p_txn, p_doc, p_process, p_node, p_detail, p_prev)::text, 'UTF8')), 'hex')
$$;

CREATE FUNCTION append_event(p_actor TEXT, p_role TEXT, p_action TEXT, p_txn TEXT, p_doc TEXT,
                             p_process TEXT, p_node TEXT, p_detail TEXT)
RETURNS BIGINT LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
  v_prev TEXT; v_seq BIGINT; v_at TIMESTAMP;
BEGIN
  PERFORM pg_advisory_xact_lock(hashtext('p2p.event_log'));
  SELECT seq, hash INTO v_seq, v_prev FROM event_log ORDER BY seq DESC LIMIT 1;
  v_seq := COALESCE(v_seq, 0) + 1;
  v_prev := COALESCE(v_prev, repeat('0', 64));
  v_at := clock_timestamp() AT TIME ZONE 'UTC';
  INSERT INTO event_log VALUES (v_seq, v_at, p_actor, p_role, p_action, p_txn, p_doc, p_process, p_node, p_detail,
    v_prev, event_hash(v_seq, v_at, p_actor, p_role, p_action, p_txn, p_doc, p_process, p_node, p_detail, v_prev));
  RETURN v_seq;
END $$;

-- Returns the first broken entry, or no row when the chain is intact.
CREATE FUNCTION verify_event_log() RETURNS TABLE (broken_seq BIGINT, reason TEXT) LANGUAGE sql STABLE AS $$
  SELECT seq, CASE WHEN prev_hash IS DISTINCT FROM expected_prev THEN 'link' ELSE 'content' END
  FROM (SELECT e.*, COALESCE(lag(hash) OVER (ORDER BY seq), repeat('0', 64)) AS expected_prev FROM event_log e) x
  WHERE prev_hash IS DISTINCT FROM expected_prev
     OR hash IS DISTINCT FROM event_hash(seq, occurred_at, actor_id, actor_role, action, txn_id, doc_id,
                                         process_id, node_id, detail, prev_hash)
  ORDER BY seq LIMIT 1
$$;

-- One fingerprint for the entries from p_first to p_last. NULL when one of them is missing.
CREATE FUNCTION merkle_root(p_first BIGINT, p_last BIGINT) RETURNS TEXT LANGUAGE plpgsql STABLE AS $$
DECLARE v TEXT[];
BEGIN
  v := ARRAY(SELECT hash FROM event_log WHERE seq BETWEEN p_first AND p_last ORDER BY seq);
  IF cardinality(v) <> p_last - p_first + 1 THEN RETURN NULL; END IF;
  WHILE cardinality(v) > 1 LOOP
    v := ARRAY(SELECT encode(sha256(convert_to(v[i] || COALESCE(v[i + 1], v[i]), 'UTF8')), 'hex') FROM generate_series(1, cardinality(v), 2) i ORDER BY i);
  END LOOP;
  RETURN v[1];
END $$;
-- Returns every seal that does not fit. A chain that somebody rewrote completely is intact in itself and is found only here.
CREATE FUNCTION verify_seals() RETURNS TABLE (broken_hour TIMESTAMP, reason TEXT) LANGUAGE sql STABLE AS $$
  SELECT anchor_hour, CASE WHEN first_seq <> expected THEN 'gap' ELSE 'content' END
  FROM (SELECT a.*, COALESCE(lag(last_seq) OVER (ORDER BY first_seq), 0) + 1 AS expected FROM ledger_anchor a) x
  WHERE first_seq <> expected OR root_hash IS DISTINCT FROM merkle_root(first_seq, last_seq)
  ORDER BY first_seq
$$;

-- Typed texts are kept beside the log. Returns every text that was changed, or deleted before its period was over.
CREATE FUNCTION text_expired(p_at TIMESTAMP) RETURNS BOOLEAN LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT extract(year FROM p_at) + (SELECT num_value FROM policy WHERE policy_key = 'TEXT_RETENTION_YEARS') < extract(year FROM now() AT TIME ZONE 'UTC')
$$;
CREATE FUNCTION verify_event_text() RETURNS TABLE (broken_seq BIGINT, field TEXT, reason TEXT) LANGUAGE sql STABLE AS $$
  SELECT e.seq, d.key, CASE WHEN t.seq IS NULL THEN 'missing' ELSE 'content' END
  FROM event_log e CROSS JOIN LATERAL jsonb_each(e.detail::jsonb) d LEFT JOIN event_text t ON t.seq = e.seq AND t.field = d.key
  WHERE jsonb_typeof(d.value) = 'object' AND d.value ? 'sha256'
    AND CASE WHEN t.seq IS NULL THEN text_expired(e.occurred_at) IS NOT TRUE
             ELSE encode(sha256(convert_to(t.salt || t.text, 'UTF8')), 'hex') <> d.value ->> 'sha256' END
  ORDER BY 1, 2
$$;

-- 2. Append-only tables -----------------------------------------------------
CREATE FUNCTION forbid_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'table % is append-only', TG_TABLE_NAME USING ERRCODE = 'insufficient_privilege';
END $$;
DO $$
DECLARE t TEXT;
BEGIN
  FOREACH t IN ARRAY ARRAY['event_log','ledger_anchor','ledger_timestamp','commitment','posting_line','receipt','receipt_line',
                           'invoice_tax','advance_settlement','deferral'] LOOP
    EXECUTE format('CREATE TRIGGER no_update_delete BEFORE UPDATE OR DELETE ON %I FOR EACH ROW EXECUTE FUNCTION forbid_change()', t);
    EXECUTE format('CREATE TRIGGER no_truncate BEFORE TRUNCATE ON %I FOR EACH STATEMENT EXECUTE FUNCTION forbid_change()', t);
  END LOOP;
END $$;

-- A typed text never changes. It can only be deleted, and only after its period.
CREATE FUNCTION keep_text() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    IF (SELECT text_expired(occurred_at) FROM event_log WHERE seq = OLD.seq) THEN RETURN OLD; END IF;
  END IF;
  RAISE EXCEPTION 'typed texts are kept unchanged until their period is over' USING ERRCODE = 'insufficient_privilege';
END $$;
CREATE TRIGGER keep_text BEFORE UPDATE OR DELETE ON event_text FOR EACH ROW EXECUTE FUNCTION keep_text();
CREATE TRIGGER no_truncate BEFORE TRUNCATE ON event_text FOR EACH STATEMENT EXECUTE FUNCTION forbid_change();

-- A posted or refused invoice is frozen; corrections are new documents.
CREATE FUNCTION freeze_closed_invoice() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF OLD.status IN ('POSTED','REFUSED') THEN
    RAISE EXCEPTION 'invoice % is closed; correct it with a new document', OLD.invoice_id USING ERRCODE = 'insufficient_privilege';
  END IF;
  RETURN COALESCE(NEW, OLD);
END $$;
CREATE TRIGGER freeze_closed BEFORE UPDATE OR DELETE ON invoice FOR EACH ROW EXECUTE FUNCTION freeze_closed_invoice();

-- Its lines, taxes, exceptions and postings are frozen with it, and nothing is added.
CREATE FUNCTION freeze_with_invoice() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE v TEXT := CASE WHEN TG_OP = 'INSERT' THEN NEW.invoice_id ELSE OLD.invoice_id END;
BEGIN
  IF EXISTS (SELECT 1 FROM invoice WHERE invoice_id = v AND status IN ('POSTED','REFUSED')) THEN
    RAISE EXCEPTION 'invoice % is closed; correct it with a new document', v USING ERRCODE = 'insufficient_privilege';
  END IF;
  RETURN COALESCE(NEW, OLD);
END $$;
DO $$
DECLARE t TEXT;
BEGIN
  FOREACH t IN ARRAY ARRAY['invoice_line','invoice_exception','invoice_tax','posting_line'] LOOP
    EXECUTE format('CREATE TRIGGER freeze_with_invoice BEFORE INSERT OR UPDATE OR DELETE ON %I FOR EACH ROW EXECUTE FUNCTION freeze_with_invoice()', t);
  END LOOP;
END $$;

-- Decided and sent documents: from the listed states on, only the listed columns may still change. Nothing is deleted.
-- Arguments: states (empty for all), columns that stay open.
CREATE FUNCTION freeze_row() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF (TG_ARGV[0] = '' OR to_jsonb(OLD) ->> 'status' = ANY (string_to_array(TG_ARGV[0], ',')))
     AND (TG_OP = 'DELETE' OR to_jsonb(NEW) - string_to_array(TG_ARGV[1], ',') <> to_jsonb(OLD) - string_to_array(TG_ARGV[1], ',')) THEN
    RAISE EXCEPTION '% is closed', TG_TABLE_NAME USING ERRCODE = 'insufficient_privilege';
  END IF;
  RETURN COALESCE(NEW, OLD);
END $$;
CREATE TRIGGER freeze_row BEFORE UPDATE OR DELETE ON requisition FOR EACH ROW EXECUTE FUNCTION freeze_row('ORDERED,REJECTED,SENT_BACK,WITHDRAWN,BUDGET_BLOCKED', '');
CREATE TRIGGER freeze_row BEFORE UPDATE OR DELETE ON approval_step FOR EACH ROW EXECUTE FUNCTION freeze_row('APPROVED,REJECTED,CANCELLED', '');
CREATE TRIGGER freeze_row BEFORE UPDATE OR DELETE ON purchase_order FOR EACH ROW WHEN (OLD.status <> 'CLOSED') EXECUTE FUNCTION freeze_row('', 'status,closed_by,closed_at');
CREATE TRIGGER freeze_closed BEFORE UPDATE OR DELETE ON purchase_order FOR EACH ROW WHEN (OLD.status = 'CLOSED') EXECUTE FUNCTION freeze_row('', '');
CREATE TRIGGER freeze_row BEFORE UPDATE OR DELETE ON po_line FOR EACH ROW EXECUTE FUNCTION freeze_row('', 'qty_received,qty_invoiced');
CREATE TRIGGER freeze_row BEFORE UPDATE OR DELETE ON contract FOR EACH ROW EXECUTE FUNCTION freeze_row('ACTIVE,ENDED,TERMINATED', 'status,ceiling_amount,base_amount,terminated_to,terminated_by');
CREATE TRIGGER freeze_row BEFORE UPDATE OR DELETE ON contract_schedule FOR EACH ROW EXECUTE FUNCTION freeze_row('POSTED,CANCELLED', '');
-- The maximum of a running contract changes only by an approved change, which an automatic step puts in force.
CREATE FUNCTION keep_maximum() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM contract c JOIN requisition q USING (contract_id) WHERE c.amends_contract_id = NEW.contract_id AND q.status = 'ORDERED'
                 AND (c.ceiling_amount, c.base_amount) IS NOT DISTINCT FROM (NEW.ceiling_amount, NEW.base_amount)) THEN
    RAISE EXCEPTION 'the maximum of % needs an approved change', NEW.contract_id USING ERRCODE = 'insufficient_privilege';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER keep_maximum BEFORE UPDATE ON contract FOR EACH ROW WHEN (OLD.status IN ('ACTIVE','ENDED','TERMINATED')
  AND (NEW.ceiling_amount, NEW.base_amount) IS DISTINCT FROM (OLD.ceiling_amount, OLD.base_amount)) EXECUTE FUNCTION keep_maximum();
CREATE FUNCTION freeze_with_requisition() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF EXISTS (SELECT 1 FROM requisition WHERE pr_id = OLD.pr_id AND status IN ('ORDERED','REJECTED','SENT_BACK','WITHDRAWN','BUDGET_BLOCKED')) THEN
    RAISE EXCEPTION 'requisition % is closed', OLD.pr_id USING ERRCODE = 'insufficient_privilege';
  END IF;
  RETURN COALESCE(NEW, OLD);
END $$;
CREATE TRIGGER freeze_with_requisition BEFORE UPDATE OR DELETE ON requisition_line FOR EACH ROW EXECUTE FUNCTION freeze_with_requisition();
CREATE TRIGGER freeze_with_requisition BEFORE UPDATE OR DELETE ON cost_share FOR EACH ROW EXECUTE FUNCTION freeze_with_requisition();

-- The shares of a line add up to 100 percent at commit.
CREATE FUNCTION check_shares() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF (SELECT SUM(pct) FROM cost_share WHERE pr_id = NEW.pr_id AND line_no = NEW.line_no) <> 100 THEN
    RAISE EXCEPTION 'the shares of line % of % do not add up to 100 percent', NEW.line_no, NEW.pr_id;
  END IF;
  RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER shares_complete AFTER INSERT OR UPDATE ON cost_share DEFERRABLE INITIALLY DEFERRED
  FOR EACH ROW EXECUTE FUNCTION check_shares();

-- What an accountant confirmed on a page is the content of the invoice. It never changes afterwards, nor does the file.
CREATE FUNCTION freeze_reading() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'DELETE' OR NEW.source_file <> OLD.source_file OR NEW.source_sha256 <> OLD.source_sha256
     OR OLD.status IN ('CONFIRMED','RETURNED') AND (NEW.confirmed, NEW.proposal, NEW.second_person, NEW.status, NEW.checked_by, NEW.checked_at)
        IS DISTINCT FROM (OLD.confirmed, OLD.proposal, OLD.second_person, OLD.status, OLD.checked_by, OLD.checked_at) THEN
    RAISE EXCEPTION 'page % is closed', OLD.reading_id USING ERRCODE = 'insufficient_privilege';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER freeze_reading BEFORE UPDATE OR DELETE ON invoice_reading FOR EACH ROW EXECUTE FUNCTION freeze_reading();

-- Persons and departments refer to each other, so this link is checked at commit.
ALTER TABLE person ADD CONSTRAINT person_dptmt FOREIGN KEY (dptmt_code) REFERENCES dptmt(dptmt_code) DEFERRABLE INITIALLY DEFERRED;

-- 3. Debits must equal credits at commit -------------------------------------
CREATE FUNCTION check_posting_balance() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE v NUMERIC;
BEGIN
  SELECT SUM(CASE side WHEN 'D' THEN amount ELSE -amount END) INTO v FROM posting_line WHERE invoice_id = NEW.invoice_id;
  IF v <> 0 THEN RAISE EXCEPTION 'posting for % is out of balance by %', NEW.invoice_id, v; END IF;
  RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER posting_balanced AFTER INSERT ON posting_line DEFERRABLE INITIALLY DEFERRED
  FOR EACH ROW EXECUTE FUNCTION check_posting_balance();

-- 4. Segregation of duties, enforced below the application ---------------------
CREATE FUNCTION check_sod() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE v_requester TEXT;
BEGIN
  IF TG_TABLE_NAME = 'approval_step' THEN
    IF NEW.status = 'APPROVED' THEN
      SELECT requester_id INTO v_requester FROM requisition WHERE pr_id = NEW.pr_id;
      IF NEW.acting_id = v_requester THEN RAISE EXCEPTION 'SoD: requester cannot approve %', NEW.pr_id; END IF;
      IF EXISTS (SELECT 1 FROM approval_step s WHERE s.pr_id = NEW.pr_id AND s.round = NEW.round AND s.step_id <> NEW.step_id AND s.status = 'APPROVED'
                 AND s.acting_id = NEW.acting_id AND (s.approver_id <> s.acting_id OR NEW.approver_id <> NEW.acting_id)) THEN
        RAISE EXCEPTION 'SoD: a substitute cannot approve % twice', NEW.pr_id;
      END IF;
    END IF;
  ELSIF TG_TABLE_NAME = 'purchase_order' THEN
    SELECT requester_id INTO v_requester FROM requisition WHERE pr_id = NEW.pr_id;
    IF NEW.buyer_id = v_requester THEN RAISE EXCEPTION 'SoD: requester cannot place order %', NEW.po_id; END IF;
  ELSIF TG_TABLE_NAME = 'receipt' THEN
    IF EXISTS (SELECT 1 FROM purchase_order o JOIN approval_step s USING (pr_id) WHERE o.po_id = NEW.po_id AND s.status <> 'CANCELLED'
               AND NEW.received_by IN (s.approver_id, s.acting_id)) THEN
      RAISE EXCEPTION 'SoD: an approver cannot confirm the receipt for %', NEW.po_id;
    END IF;
  ELSIF TG_TABLE_NAME = 'invoice' THEN
    IF NEW.posted_by = NEW.service_by THEN RAISE EXCEPTION 'SoD: whoever confirmed the service cannot release %', NEW.invoice_id; END IF;
    IF NEW.posted_by <> 'SYSTEM' AND (TG_OP = 'INSERT' OR NEW.posted_by IS DISTINCT FROM OLD.posted_by) AND (
         EXISTS (SELECT 1 FROM requisition q WHERE q.txn_id = NEW.txn_id AND q.requester_id = NEW.posted_by)
         OR EXISTS (SELECT 1 FROM approval_step s JOIN requisition q USING (pr_id) WHERE q.txn_id = NEW.txn_id AND s.acting_id = NEW.posted_by)
         OR EXISTS (SELECT 1 FROM receipt r JOIN purchase_order o USING (po_id) WHERE o.txn_id = NEW.txn_id AND r.received_by = NEW.posted_by)) THEN
      RAISE EXCEPTION 'SoD: requester, approver or receiver cannot release %', NEW.invoice_id;
    END IF;
    IF NEW.posted_by IS NOT NULL AND EXISTS (SELECT 1 FROM invoice_reading r WHERE (r.invoice_id = NEW.invoice_id OR r.source_sha256 = NEW.source_sha256) AND r.status = 'CONFIRMED' AND r.second_person
                                             AND NEW.posted_by IN (r.checked_by, 'SYSTEM')) THEN
      RAISE EXCEPTION 'SoD: % needs release by another accountant', NEW.invoice_id;
    END IF;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER sod BEFORE INSERT OR UPDATE ON invoice FOR EACH ROW EXECUTE FUNCTION check_sod();
CREATE TRIGGER sod BEFORE INSERT OR UPDATE ON approval_step FOR EACH ROW EXECUTE FUNCTION check_sod();
CREATE TRIGGER sod BEFORE INSERT OR UPDATE ON purchase_order FOR EACH ROW EXECUTE FUNCTION check_sod();
CREATE TRIGGER sod BEFORE INSERT ON receipt FOR EACH ROW EXECUTE FUNCTION check_sod();

-- The event log refers to people by their pseudonym, so HRTB can never change it.
CREATE FUNCTION keep_log_id() RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'The pseudonym of % cannot change', OLD.person_id USING ERRCODE = 'insufficient_privilege';
END $$;
CREATE TRIGGER keep_log_id BEFORE UPDATE ON person FOR EACH ROW WHEN (NEW.log_id IS DISTINCT FROM OLD.log_id) EXECUTE FUNCTION keep_log_id();

-- 5. Database roles -----------------------------------------------------------
-- p2p_app: requests of signed-in persons. p2p_worker: automatic steps and master data interfaces, sees all rows.
-- p2p_audit: read only. None of them may change the schema; the table owner is used by migrations only.
DO $$
DECLARE r TEXT;
BEGIN
  FOREACH r IN ARRAY ARRAY['p2p_app','p2p_worker','p2p_audit'] LOOP
    BEGIN
      EXECUTE format('CREATE ROLE %I NOLOGIN', r);
    EXCEPTION WHEN duplicate_object THEN NULL; -- roles are shared by all databases of a server
    END;
  END LOOP;
END $$;
GRANT USAGE ON SCHEMA public TO p2p_app, p2p_worker, p2p_audit;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO p2p_app, p2p_audit;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA public TO p2p_worker;
-- Persons change documents, their own substitutes and the catalogue. Master data, roles, limits and rules stay read only.
GRANT INSERT, UPDATE ON txn, requisition, requisition_line, cost_share, approval_step, rfq, rfq_bid, purchase_order, po_line, contract, contract_schedule,
                        invoice, invoice_reading, invoice_line, invoice_exception, asset_candidate, outbound_message, control_alert, ai_suggestion,
                        delegation, catalogue, catalogue_item, catalogue_change TO p2p_app;
GRANT INSERT ON commitment, receipt, receipt_line, invoice_tax, advance_settlement, posting_line, deferral, process_command, index_value, event_text, request_key TO p2p_app;
GRANT UPDATE (answer) ON request_key TO p2p_app;
GRANT DELETE ON event_text TO p2p_worker;             -- the trigger allows it only after the period
GRANT DELETE ON request_key TO p2p_worker;            -- once a day, everything older than a day
REVOKE UPDATE ON event_log, ledger_anchor, ledger_timestamp, commitment, posting_line, receipt, receipt_line,
                 invoice_tax, advance_settlement, deferral, index_value, event_text FROM p2p_worker;
REVOKE INSERT ON event_log FROM p2p_worker;           -- only through append_event()
REVOKE SELECT ON process_command, process_step FROM p2p_app;
-- Persons read all columns of the employee list except the pseudonym. See p2p_person() in section 6.
REVOKE SELECT ON person FROM p2p_app;
GRANT SELECT (person_id, name, ent_code, dptmt_code, manager_id, job_title, active) ON person TO p2p_app;
-- The original of an invoice shows a bank account. Persons get the file only through p2p_original() in section 6.
REVOKE SELECT ON invoice FROM p2p_app;
DO $$ BEGIN
  EXECUTE (SELECT 'GRANT SELECT (' || string_agg(quote_ident(column_name), ', ' ORDER BY ordinal_position) || ') ON invoice TO p2p_app'
           FROM information_schema.columns WHERE table_schema = 'public' AND table_name = 'invoice' AND column_name <> 'source_file');
END $$;
REVOKE EXECUTE ON FUNCTION append_event(TEXT,TEXT,TEXT,TEXT,TEXT,TEXT,TEXT,TEXT), verify_event_log(), verify_event_text(), verify_seals(), merkle_root(BIGINT,BIGINT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION append_event(TEXT,TEXT,TEXT,TEXT,TEXT,TEXT,TEXT,TEXT) TO p2p_worker;
GRANT EXECUTE ON FUNCTION verify_event_log(), verify_event_text(), verify_seals(), merkle_root(BIGINT,BIGINT) TO p2p_worker, p2p_audit;  -- needs all rows

-- 6. Row-level security --------------------------------------------------------
-- The API sets only the person:  SET LOCAL p2p.person = '...'  from the signed-in user's token.
-- What this person may see follows from the tables. No person set, or a person who has left: no documents.
-- The functions run with the rights of the owner, so that one policy can look into a table protected by another.
CREATE FUNCTION p2p_me() RETURNS TEXT LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT person_id FROM person WHERE person_id = current_setting('p2p.person', true) AND active
$$;
-- The event log knows people only under their pseudonym from HRTB.
CREATE FUNCTION p2p_my_log_id() RETURNS TEXT LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT log_id FROM person WHERE person_id = p2p_me()
$$;
CREATE FUNCTION p2p_ents(VARIADIC p_roles TEXT[]) RETURNS SETOF TEXT LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT DISTINCT ent_code FROM role_assignment WHERE person_id = p2p_me() AND role = ANY (p_roles)
$$;
CREATE FUNCTION p2p_own() RETURNS SETOF TEXT LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT pr_id FROM requisition WHERE requester_id = p2p_me()
$$;
CREATE FUNCTION p2p_to_approve() RETURNS SETOF TEXT LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT pr_id FROM approval_step WHERE (approver_id = p2p_me() OR acting_id = p2p_me()) AND status <> 'CANCELLED'
$$;
-- Purchases whose receipt I may confirm as a substitute today, and those I have confirmed. Never the ones I approve.
CREATE FUNCTION p2p_receives() RETURNS SETOF TEXT LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT pr_id FROM requisition WHERE requester_id IN (SELECT delegator_id FROM delegation WHERE delegate_id = p2p_me() AND task = 'RECEIPT' AND status = 'ACTIVE'
                                                         AND current_date BETWEEN valid_from AND valid_to)
                                  AND pr_id NOT IN (SELECT p2p_to_approve())
  UNION SELECT pr_id FROM purchase_order JOIN receipt USING (po_id) WHERE received_by = p2p_me()
$$;
-- Purchases with a late step of my own staff. The daily run names the manager. He or she sees them like an approver.
CREATE FUNCTION p2p_escalated() RETURNS SETOF TEXT LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT pr_id FROM reminder JOIN requisition USING (txn_id) WHERE person_id = p2p_me() AND kind = 'ESCALATION'
$$;
CREATE FUNCTION p2p_txns(p_approver BOOLEAN) RETURNS SETOF TEXT LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT txn_id FROM requisition WHERE pr_id IN (SELECT p2p_own()) OR pr_id IN (SELECT p2p_receives()) OR p_approver AND (pr_id IN (SELECT p2p_to_approve()) OR pr_id IN (SELECT p2p_escalated()))
$$;
CREATE FUNCTION p2p_contracts() RETURNS SETOF TEXT LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT contract_id FROM requisition WHERE contract_id IS NOT NULL AND (pr_id IN (SELECT p2p_own()) OR pr_id IN (SELECT p2p_to_approve()))
$$;
CREATE FUNCTION p2p_budgets() RETURNS SETOF TEXT LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT budget_id FROM budget b WHERE dimension = 'DPTMT' AND EXISTS (SELECT 1 FROM dptmt d WHERE d.dptmt_code = b.code AND d.manager_id = p2p_me())
                                    OR dimension = 'PROJ' AND EXISTS (SELECT 1 FROM project p WHERE p.proj_code = b.code AND p.owner_id = p2p_me())
$$;
-- The name behind a pseudonym that a person has met in an entry he or she may read. There is no way from a name to its pseudonym.
CREATE FUNCTION p2p_person(p_log_id TEXT) RETURNS TEXT LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT person_id FROM person WHERE log_id = p_log_id AND p2p_me() IS NOT NULL
$$;
-- The entry of a signed-in person. The actor follows from the sign-in, and the role must be held.
CREATE FUNCTION append_my_event(p_role TEXT, p_action TEXT, p_txn TEXT, p_doc TEXT, p_process TEXT, p_node TEXT, p_detail TEXT)
RETURNS BIGINT LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
  IF p2p_me() IS NULL THEN
    RAISE EXCEPTION 'nobody is signed in' USING ERRCODE = 'insufficient_privilege';
  ELSIF p_role NOT IN ('REQUESTER','APPROVER','NONE') AND NOT EXISTS (SELECT p2p_ents(p_role)) THEN  -- approvers follow from HRTB, NONE marks a blocked attempt
    RAISE EXCEPTION 'the role % is not held', p_role USING ERRCODE = 'insufficient_privilege';
  END IF;
  RETURN append_event(p2p_my_log_id(), p_role, p_action, p_txn, p_doc, p_process, p_node, p_detail);
END $$;
-- The file of an invoice: accountants of the entity and supervision, the same rule as for pages.
CREATE FUNCTION p2p_original(p_invoice TEXT) RETURNS BYTEA LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT source_file FROM invoice WHERE invoice_id = p_invoice AND ent_code IN (SELECT p2p_ents('ACCOUNTANT', 'SUPERVISOR'))
$$;
REVOKE EXECUTE ON FUNCTION p2p_original(TEXT), p2p_person(TEXT), append_my_event(TEXT,TEXT,TEXT,TEXT,TEXT,TEXT,TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION p2p_original(TEXT), p2p_person(TEXT), append_my_event(TEXT,TEXT,TEXT,TEXT,TEXT,TEXT,TEXT) TO p2p_app;
REVOKE EXECUTE ON FUNCTION p2p_me(), p2p_my_log_id(), p2p_ents(TEXT[]), p2p_own(), p2p_to_approve(), p2p_receives(), p2p_escalated(), p2p_txns(BOOLEAN), p2p_contracts(), p2p_budgets() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION p2p_me(), p2p_my_log_id(), p2p_ents(TEXT[]), p2p_own(), p2p_to_approve(), p2p_receives(), p2p_escalated(), p2p_txns(BOOLEAN), p2p_contracts(), p2p_budgets() TO p2p_app;

-- One line per table: who sees a row, who adds one, who changes one. {ALL} are the ENTs of purchasers, accountants and
-- supervision, {ACT} the same without supervision, which therefore reads documents and never writes them.
-- A sub-select without reference to the row is evaluated once per query, not once per row.
DO $$
DECLARE p RECORD; r TEXT; k TEXT; v TEXT;
BEGIN
  FOR p IN SELECT * FROM (VALUES
    ('txn', 'ent_code IN {ALL} OR txn_id IN (SELECT p2p_txns(true))', 'ent_code IN {ACT} OR ent_code IN {REQ}', 'ent_code IN {ACT}'),
    ('requisition', 'ent_code IN {ALL} OR requester_id = {ME} OR pr_id IN {APPR} OR pr_id IN {GET} OR pr_id IN {LATE}', 'requester_id = {ME} AND ent_code IN {REQ}', 'ent_code IN {ACT} OR requester_id = {ME} OR pr_id IN {APPR}'),
    ('requisition_line', '{PR}', '{PR_ACT} OR pr_id IN {OWN}', NULL),
    ('cost_share', '{PR}', '{PR_ACT} OR pr_id IN {OWN}', NULL),
    ('approval_step', '{PR}', '{PR_ACT} OR pr_id IN {OWN} OR pr_id IN {APPR}', '{PR_ACT} OR pr_id IN {APPR}'),
    ('rfq', '{PR}', '{PR_ACT}', NULL),
    ('rfq_bid', '{BID} IN {ALL})', '{BID} IN {ACT})', NULL),
    ('purchase_order', 'ent_code IN {ALL} OR pr_id IN {OWN} OR pr_id IN {GET}', 'ent_code IN {ACT}', 'ent_code IN {ACT} OR pr_id IN {OWN} OR pr_id IN {GET}'),
    ('po_line', '{PO}', '{PO_ACT}', '{PO_ACT} OR {PO_OWN}'),
    ('receipt', '{PO}', 'received_by = {ME} AND ({PO_ACT} OR {PO_OWN})', NULL),
    ('receipt_line', 'EXISTS (SELECT 1 FROM receipt x WHERE x.receipt_id = {T}.receipt_id)',
                     'EXISTS (SELECT 1 FROM receipt x WHERE x.receipt_id = {T}.receipt_id AND x.received_by = {ME})', NULL),
    -- Framework contracts are the source of the catalogue and, like the catalogue, visible to everybody.
    ('contract', '{ME} IS NOT NULL AND contract_type = ''FRAMEWORK'' OR ent_code IN {ALL} OR owner_id = {ME} OR contract_id IN (SELECT p2p_contracts())', 'ent_code IN {ACT}', NULL),
    ('contract_schedule', 'EXISTS (SELECT 1 FROM contract x WHERE x.contract_id = {T}.contract_id)',
                          'EXISTS (SELECT 1 FROM contract x WHERE x.contract_id = {T}.contract_id AND x.ent_code IN {ACT})', NULL),
    -- Published index values: accountants add them, nobody changes them. Purchasers own the contracts and cannot add any.
    ('index_value', 'true', 'recorded_by = {ME} AND EXISTS (SELECT p2p_ents(''ACCOUNTANT''))', NULL),
    ('invoice', 'ent_code IN {ALL} OR txn_id IN (SELECT p2p_txns(false))', 'ent_code IN {ACT}', NULL),
    -- A page shows bank accounts and prices. Without a known order every accountant can take it.
    ('invoice_reading', 'ent_code IN {AP} OR ent_code IS NULL AND EXISTS (SELECT p2p_ents(''ACCOUNTANT'', ''SUPERVISOR''))', 'ent_code IN {ACC} OR ent_code IS NULL AND EXISTS (SELECT p2p_ents(''ACCOUNTANT''))', NULL),
    ('invoice_line', '{INV}', '{INV_ACT}', NULL), ('invoice_tax', '{INV}', '{INV_ACT}', NULL), ('invoice_exception', '{INV}', '{INV_ACT}', NULL),
    ('posting_line', '{INV}', '{INV_ACT}', NULL), ('asset_candidate', '{INV}', '{INV_ACT}', NULL), ('deferral', '{INV}', '{INV_ACT}', NULL), ('psft_voucher', '{INV}', NULL, NULL),
    ('advance_settlement', 'EXISTS (SELECT 1 FROM invoice x WHERE x.invoice_id = {T}.final_invoice_id)',
                           'EXISTS (SELECT 1 FROM invoice x WHERE x.invoice_id = {T}.final_invoice_id AND x.ent_code IN {ACT})', NULL),
    ('budget', 'ent_code IN {ALL} OR budget_id IN (SELECT p2p_budgets())', NULL, NULL),
    ('commitment', 'EXISTS (SELECT 1 FROM budget x WHERE x.budget_id = {T}.budget_id)',
                   'EXISTS (SELECT 1 FROM budget x WHERE x.budget_id = {T}.budget_id AND x.ent_code IN {ACT})', NULL),
    ('outbound_message', '{TXN} IN {ALL})', '{TXN} IN {ACT})', NULL),
    ('event_log', 'actor_id = {LOG} OR txn_id IN (SELECT p2p_txns(false)) OR {SUP} AND txn_id IS NULL OR {TXN} IN {ALL})', NULL, NULL),
    ('event_text', 'EXISTS (SELECT 1 FROM event_log x WHERE x.seq = {T}.seq)', 'EXISTS (SELECT 1 FROM event_log x WHERE x.seq = {T}.seq AND x.actor_id = {LOG})', NULL),
    ('ledger_anchor', '{SUP}', NULL, NULL), ('ledger_timestamp', '{SUP}', NULL, NULL),
    -- A blocked attempt raises a finding which its author cannot see.
    -- Reminders are written by the daily run only.
    ('reminder', 'person_id = {ME} OR {SUP}', NULL, NULL),
    ('control_alert', '{SUP}', 'status = ''OPEN'' AND {ME} IS NOT NULL', '{SUP}'),
    ('ai_suggestion', 'person_id = {ME} OR {SUP}', 'person_id = {ME}', NULL),
    ('delegation', 'true', 'named_by = {ME} AND (delegator_id = {ME} OR {BOSS})', 'delegator_id = {ME} OR delegate_id = {ME} OR {BOSS}'),
    ('catalogue', 'true', '{BUY}', NULL), ('catalogue_item', 'true', '{BUY}', NULL), ('catalogue_change', 'true', '{BUY}', NULL),
    ('process_command', NULL, '{ME} IS NOT NULL', NULL),
    ('process_step', NULL, NULL, NULL),
    ('request_key', 'person_id = {ME}', 'person_id = {ME}', NULL)
  ) AS d (t, sees, adds, changes) LOOP
    p.changes := COALESCE(p.changes, p.adds);  -- NULL: as for adding. Without the grant above, a table stays closed.
    FOREACH r IN ARRAY ARRAY[
      '{PR}>EXISTS (SELECT 1 FROM requisition x WHERE x.pr_id = {T}.pr_id)',
      '{PR_ACT}>EXISTS (SELECT 1 FROM requisition x WHERE x.pr_id = {T}.pr_id AND x.ent_code IN {ACT})',
      '{BID}>EXISTS (SELECT 1 FROM rfq y JOIN requisition x ON x.pr_id = y.pr_id WHERE y.rfq_id = {T}.rfq_id AND x.ent_code',
      '{PO}>EXISTS (SELECT 1 FROM purchase_order x WHERE x.po_id = {T}.po_id)',
      '{PO_ACT}>EXISTS (SELECT 1 FROM purchase_order x WHERE x.po_id = {T}.po_id AND x.ent_code IN {ACT})',
      '{PO_OWN}>EXISTS (SELECT 1 FROM purchase_order x WHERE x.po_id = {T}.po_id AND (x.pr_id IN {OWN} OR x.pr_id IN {GET}))',
      '{INV}>EXISTS (SELECT 1 FROM invoice x WHERE x.invoice_id = {T}.invoice_id)',
      '{INV_ACT}>EXISTS (SELECT 1 FROM invoice x WHERE x.invoice_id = {T}.invoice_id AND x.ent_code IN {ACT})',
      '{TXN}>EXISTS (SELECT 1 FROM txn x WHERE x.txn_id = {T}.txn_id AND x.ent_code',
      '{BOSS}>EXISTS (SELECT 1 FROM person x WHERE x.person_id = {T}.delegator_id AND x.manager_id = {ME})',
      '{SUP}>EXISTS (SELECT p2p_ents(''SUPERVISOR''))', '{BUY}>EXISTS (SELECT p2p_ents(''PURCHASER''))',
      '{ALL}>(SELECT p2p_ents(''PURCHASER'', ''ACCOUNTANT'', ''SUPERVISOR''))', '{ACT}>(SELECT p2p_ents(''PURCHASER'', ''ACCOUNTANT''))',
      '{AP}>(SELECT p2p_ents(''ACCOUNTANT'', ''SUPERVISOR''))', '{ACC}>(SELECT p2p_ents(''ACCOUNTANT''))',
      '{REQ}>(SELECT p2p_ents(''REQUESTER''))', '{OWN}>(SELECT p2p_own())', '{APPR}>(SELECT p2p_to_approve())', '{GET}>(SELECT p2p_receives())', '{LATE}>(SELECT p2p_escalated())', '{ME}>(SELECT p2p_me())', '{LOG}>(SELECT p2p_my_log_id())', '{T}>' || p.t] LOOP
      k := split_part(r, '>', 1);
      v := substr(r, length(k) + 2);
      p.sees := replace(p.sees, k, v);
      p.adds := replace(p.adds, k, v);
      p.changes := replace(p.changes, k, v);
    END LOOP;
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', p.t);
    EXECUTE format('CREATE POLICY worker_all ON %I TO p2p_worker USING (true)', p.t);
    EXECUTE format('CREATE POLICY audit_all ON %I FOR SELECT TO p2p_audit USING (true)', p.t);
    IF p.sees IS NOT NULL THEN EXECUTE format('CREATE POLICY person_sees ON %I FOR SELECT TO p2p_app USING (%s)', p.t, p.sees); END IF;
    IF p.adds IS NOT NULL THEN EXECUTE format('CREATE POLICY person_adds ON %I FOR INSERT TO p2p_app WITH CHECK (%s)', p.t, p.adds); END IF;
    IF p.changes IS NOT NULL THEN EXECUTE format('CREATE POLICY person_changes ON %I FOR UPDATE TO p2p_app USING (%s)', p.t, p.changes); END IF;
  END LOOP;
END $$;
-- A person writes messages into the queue and puts a refused one back. Only the worker sends them and records an answer.
CREATE POLICY person_queues ON outbound_message AS RESTRICTIVE FOR INSERT TO p2p_app WITH CHECK (status = 'QUEUED' AND attempts = 0 AND answered_at IS NULL);
CREATE POLICY person_repeats ON outbound_message AS RESTRICTIVE FOR UPDATE TO p2p_app USING (status = 'FAILED') WITH CHECK (status = 'QUEUED');
REVOKE UPDATE ON outbound_message FROM p2p_app;
GRANT UPDATE (status) ON outbound_message TO p2p_app;

-- 7. Indexes for the main worklists and controls --------------------------------
CREATE UNIQUE INDEX ux_one_holder ON role_assignment (ent_code, role) WHERE role IN ('CONTROLLER','SECOND_APPROVER');
CREATE INDEX ix_step_open ON approval_step (acting_id, status);
CREATE INDEX ix_step_approver ON approval_step (approver_id);
CREATE INDEX ix_req_requester ON requisition (requester_id);
CREATE INDEX ix_req_status ON requisition (ent_code, status);
CREATE INDEX ix_po_status ON purchase_order (ent_code, status);
CREATE INDEX ix_inv_status ON invoice (ent_code, status, due_date);
CREATE UNIQUE INDEX ux_inv_duplicate ON invoice (supplier_id, upper(regexp_replace(supplier_invoice_no, '[^A-Za-z0-9]', '', 'g')))
  WHERE status = 'POSTED';  -- a duplicate may be received and refused, never posted twice
CREATE UNIQUE INDEX ux_reading_file ON invoice_reading (source_sha256) WHERE status <> 'RETURNED';
CREATE INDEX ix_reading_open ON invoice_reading (ent_code) WHERE status = 'OPEN';
CREATE INDEX ix_commitment_budget ON commitment (budget_id, kind);
CREATE INDEX ix_event_txn ON event_log (txn_id, seq);
CREATE INDEX ix_outbox_open ON outbound_message (created_at) WHERE status = 'QUEUED';
CREATE INDEX ix_exception_open ON invoice_exception (owner_role) WHERE status = 'OPEN';

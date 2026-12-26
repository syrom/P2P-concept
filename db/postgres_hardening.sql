-- PostgreSQL-only controls on top of core.sql: append-only tables, hash chain,
-- database roles, row-level security and indexes. Idempotence is handled by the migration tool.

-- 1. Hash-chained event log -------------------------------------------------
-- Writers call append_event(); the function serialises appends before reading the chain head,
-- otherwise two concurrent sessions could fork the chain.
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

-- 2. Append-only tables -----------------------------------------------------
CREATE FUNCTION forbid_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'table % is append-only', TG_TABLE_NAME USING ERRCODE = 'insufficient_privilege';
END $$;
DO $$
DECLARE t TEXT;
BEGIN
  FOREACH t IN ARRAY ARRAY['event_log','ledger_anchor','commitment','posting_line','receipt','receipt_line',
                           'invoice_tax','advance_settlement','deferral'] LOOP
    EXECUTE format('CREATE TRIGGER no_update_delete BEFORE UPDATE OR DELETE ON %I FOR EACH ROW EXECUTE FUNCTION forbid_change()', t);
    EXECUTE format('CREATE TRIGGER no_truncate BEFORE TRUNCATE ON %I FOR EACH STATEMENT EXECUTE FUNCTION forbid_change()', t);
  END LOOP;
END $$;

-- A posted or refused invoice is frozen; corrections are new documents.
CREATE FUNCTION freeze_closed_invoice() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF OLD.status IN ('POSTED','REFUSED') THEN
    RAISE EXCEPTION 'invoice % is closed; correct it with a new document', OLD.invoice_id USING ERRCODE = 'insufficient_privilege';
  END IF;
  RETURN COALESCE(NEW, OLD);
END $$;
CREATE TRIGGER freeze_closed BEFORE UPDATE OR DELETE ON invoice FOR EACH ROW EXECUTE FUNCTION freeze_closed_invoice();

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
    END IF;
  ELSIF TG_TABLE_NAME = 'purchase_order' THEN
    SELECT requester_id INTO v_requester FROM requisition WHERE pr_id = NEW.pr_id;
    IF NEW.buyer_id = v_requester THEN RAISE EXCEPTION 'SoD: requester cannot place order %', NEW.po_id; END IF;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER sod BEFORE INSERT OR UPDATE ON approval_step FOR EACH ROW EXECUTE FUNCTION check_sod();
CREATE TRIGGER sod BEFORE INSERT OR UPDATE ON purchase_order FOR EACH ROW EXECUTE FUNCTION check_sod();

-- 5. Database roles -----------------------------------------------------------
-- p2p_app: application, no DDL. p2p_audit: read only. Table owner is used by migrations only.
DO $$ BEGIN CREATE ROLE p2p_app NOLOGIN; EXCEPTION WHEN duplicate_object THEN NULL; END $$; -- roles are shared by all databases of a server
DO $$ BEGIN CREATE ROLE p2p_audit NOLOGIN; EXCEPTION WHEN duplicate_object THEN NULL; END $$; -- roles are shared by all databases of a server
GRANT USAGE ON SCHEMA public TO p2p_app, p2p_audit;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA public TO p2p_app;
REVOKE UPDATE ON event_log, ledger_anchor, commitment, posting_line, receipt, receipt_line,
                 invoice_tax, advance_settlement, deferral FROM p2p_app;
REVOKE INSERT ON event_log FROM p2p_app;              -- only through append_event()
REVOKE EXECUTE ON FUNCTION append_event(TEXT,TEXT,TEXT,TEXT,TEXT,TEXT,TEXT,TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION append_event(TEXT,TEXT,TEXT,TEXT,TEXT,TEXT,TEXT,TEXT) TO p2p_app;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO p2p_audit;

-- 6. Row-level security by ENT -------------------------------------------------
-- The API sets  SET LOCAL p2p.ents = 'FR01,DE01'  from the signed-in user's token.
DO $$
DECLARE t TEXT;
BEGIN
  FOREACH t IN ARRAY ARRAY['requisition','purchase_order','invoice','contract','budget'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format($p$CREATE POLICY ent_scope ON %I TO p2p_app
      USING (ent_code = ANY (string_to_array(current_setting('p2p.ents', true), ',')))$p$, t);
    EXECUTE format('CREATE POLICY audit_all ON %I FOR SELECT TO p2p_audit USING (true)', t);
  END LOOP;
END $$;

-- 7. Indexes for the main worklists and controls --------------------------------
CREATE INDEX ix_step_open ON approval_step (acting_id) WHERE status = 'PENDING';
CREATE INDEX ix_req_status ON requisition (ent_code, status);
CREATE INDEX ix_po_status ON purchase_order (ent_code, status);
CREATE INDEX ix_inv_status ON invoice (ent_code, status, due_date);
CREATE UNIQUE INDEX ux_inv_duplicate ON invoice (supplier_id, upper(regexp_replace(supplier_invoice_no, '[^A-Za-z0-9]', '', 'g')))
  WHERE status = 'POSTED';  -- a duplicate may be received and refused, never posted twice
CREATE INDEX ix_commitment_budget ON commitment (budget_id, kind);
CREATE INDEX ix_event_txn ON event_log (txn_id, seq);
CREATE INDEX ix_outbox_open ON outbound_message (created_at) WHERE status = 'QUEUED';
CREATE INDEX ix_exception_open ON invoice_exception (owner_role) WHERE status = 'OPEN';

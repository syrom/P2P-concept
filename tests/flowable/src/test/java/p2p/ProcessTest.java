package p2p;

import static org.junit.jupiter.api.Assertions.*;

import java.io.InputStream;
import java.nio.file.*;
import java.util.*;
import java.util.stream.*;
import org.flowable.dmn.engine.*;
import org.flowable.engine.*;
import org.flowable.engine.impl.cfg.StandaloneInMemProcessEngineConfiguration;
import org.flowable.engine.runtime.ProcessInstance;
import org.flowable.task.api.Task;
import org.junit.jupiter.api.*;

/** Deploys the generated BPMN and DMN files on Flowable and walks the main paths of every process. */
class ProcessTest {
    static final Path DIR = Path.of("..", "..", "processes");
    static ProcessEngine engine;

    @BeforeAll
    static void deploy() throws Exception {
        engine = new StandaloneInMemProcessEngineConfiguration().setJdbcUrl("jdbc:h2:mem:p2p;DB_CLOSE_DELAY=-1").buildProcessEngine();
        var d = engine.getRepositoryService().createDeployment();
        try (Stream<Path> files = Files.list(DIR)) {
            for (Path f : files.filter(p -> p.toString().endsWith(".bpmn")).toList())
                d.addString(f.getFileName() + "20.xml", Files.readString(f));
        }
        d.deploy();
    }

    /** Runs external-worker jobs, receive tasks and timers until only human tasks are left. Workers add their result variables. */
    static List<String> run(Map<String, Map<String, Object>> results) {
        List<String> done = new ArrayList<>();
        for (int guard = 0; guard < 200; guard++) {
            boolean moved = false;
            for (var job : engine.getManagementService().createExternalWorkerJobQuery().list()) {
                String topic = job.getJobHandlerConfiguration();
                var got = engine.getManagementService().createExternalWorkerJobAcquireBuilder().topic(topic, java.time.Duration.ofMinutes(1)).acquireAndLock(1, "w");
                for (var j : got) {
                    engine.getManagementService().createExternalWorkerCompletionBuilder(j.getId(), "w").variables(results.getOrDefault(j.getElementId(), j.getElementId().equals("read_answer") ? Map.of("voucherOk", true) : Map.of())).complete();
                    done.add(j.getElementId());
                    moved = true;
                }
            }
            // Completing a worker task only queues the continuation; the async executor does this step in production.
            for (var j : engine.getManagementService().createJobQuery().list()) {
                engine.getManagementService().executeJob(j.getId());
                moved = true;
            }
            if (moved) continue;
            for (var e : engine.getRuntimeService().createExecutionQuery().list()) {
                if (e.getActivityId() != null && Set.of("submit_bid", "deliver", "await_invoice").contains(e.getActivityId())) {
                    engine.getRuntimeService().trigger(e.getId());
                    done.add(e.getActivityId());
                    moved = true;
                    break;
                }
            }
            for (var t : engine.getManagementService().createTimerJobQuery().list()) {
                engine.getManagementService().moveTimerToExecutableJob(t.getId());
                engine.getManagementService().executeJob(t.getId());
                done.add("timer");
                moved = true;
            }
            if (!moved) return done;
        }
        throw new IllegalStateException("process does not settle");
    }

    static Task task(String key) {
        Task t = engine.getTaskService().createTaskQuery().taskDefinitionKey(key).singleResult();
        assertNotNull(t, "expected open task " + key + ", open: " + engine.getTaskService().createTaskQuery().list());
        return t;
    }

    static void complete(String key, Map<String, Object> vars) { engine.getTaskService().complete(task(key).getId(), vars); }

    static void assertEnded(ProcessInstance pi, String endId) {
        var h = engine.getHistoryService();
        assertNotNull(h.createHistoricProcessInstanceQuery().processInstanceId(pi.getId()).singleResult().getEndTime());
        assertEquals(1, h.createHistoricActivityInstanceQuery().processInstanceId(pi.getId()).activityId(endId).count(), "end " + endId);
    }

    static ProcessInstance start(String key, Map<String, Object> vars) { return engine.getRuntimeService().startProcessInstanceByKey(key, vars); }

    /** Approvers as the rules send them: ID and the reason why this person has to approve. */
    static List<Map<String, String>> route(String... ids) { return Stream.of(ids).map(i -> Map.of("id", i, "basis", "test")).toList(); }

    static Map<String, Map<String, Object>> noInvoiceIssues() {
        return Map.of("match", Map.of("exceptions", false, "autoPost", true, "paymentType", "STANDARD"));
    }

    @AfterEach
    void clean() {
        engine.getRuntimeService().createProcessInstanceQuery().excludeSubprocesses(true).list()
            .forEach(p -> engine.getRuntimeService().deleteProcessInstance(p.getId(), "test end"));
    }

    @Test
    void runtimeApproversActInOrder() {
        var pi = start("requisition_to_order", Map.of("approvers", route("P-FR-OWNER", "P-DE-TECH", "P-US-FIN"), "approved", true));
        complete("capture", Map.of());
        run(Map.of("check_budget", Map.of("budgetResult", "OK")));
        for (String who : List.of("P-FR-OWNER", "P-DE-TECH", "P-US-FIN")) {
            assertEquals(who, task("approve").getAssignee());
            complete("approve", Map.of("approved", true, "channel", "BUYER"));
        }
        complete("place_order", Map.of());
        run(Map.of());
        assertEnded(pi, "end_ordered");
    }

    @Test
    void firstRejectionStopsTheRoute() {
        var pi = start("requisition_to_order", Map.of("approvers", route("A", "B"), "approved", true));
        complete("capture", Map.of());
        run(Map.of("check_budget", Map.of("budgetResult", "OVER")));
        complete("approve", Map.of("approved", false));
        assertTrue(run(Map.of()).contains("release"));
        assertEnded(pi, "end_rejected");
    }

    @Test
    void blockedBudgetEndsBeforeApproval() {
        var pi = start("requisition_to_order", Map.of("approvers", route("A"), "approved", true));
        complete("capture", Map.of());
        run(Map.of("check_budget", Map.of("budgetResult", "BLOCKED")));
        assertEnded(pi, "end_blocked");
    }

    @Test
    void awardAboveApprovalGoesBackToApprovers() {
        var pi = start("requisition_to_order", Map.of("approvers", route("A"), "approved", true));
        complete("capture", Map.of());
        run(Map.of("check_budget", Map.of("budgetResult", "OK")));
        complete("approve", Map.of("approved", true, "channel", "SOURCING"));
        complete("prepare_rfq", Map.of());
        run(Map.of());
        complete("evaluate", Map.of());
        run(Map.of("record_award", Map.of("awardAboveApproval", true)));
        complete("approve", Map.of("approved", true, "channel", "BUYER"));
        complete("place_order", Map.of());
        run(Map.of());
        assertEnded(pi, "end_ordered");
    }

    @Test
    void partialReceiptWaitsForTheRest() {
        var pi = start("receive_and_confirm", Map.of());
        run(Map.of());
        complete("confirm", Map.of());
        run(Map.of("update_order", Map.of("complete", false)));
        complete("confirm", Map.of());
        run(Map.of("update_order", Map.of("complete", true)));
        assertEnded(pi, "end_received");
    }

    @Test
    void everyPaymentTypeReachesPsftAndKyriba() {
        Map<String, String> branch = Map.of("STANDARD", "pay_standard", "RECURRING", "pay_standard", "DIRECT_DEBIT", "pay_direct_debit",
            "CARD", "pay_card", "ADVANCE", "pay_advance", "CREDIT_NOTE", "pay_credit");
        branch.forEach((type, node) -> {
            var pi = start("invoice_to_voucher", Map.of());
            var done = run(Map.of("match", Map.of("exceptions", false, "autoPost", true, "paymentType", type)));
            assertTrue(done.containsAll(List.of(node, "send_psft", "send_kyriba")), type + ": " + done);
            assertEnded(pi, "end_posted");
        });
    }

    @Test
    void aRefusedVoucherWaitsForThePerson() {
        var pi = start("invoice_to_voucher", Map.of());
        var results = new HashMap<>(noInvoiceIssues());
        results.put("read_answer", Map.of("voucherOk", false));
        var done = run(results);
        assertTrue(done.contains("send_psft") && !done.contains("send_kyriba"), done.toString());
        complete("correct_voucher", Map.of());
        done = run(Map.of());
        assertTrue(done.containsAll(List.of("send_psft", "read_answer", "send_kyriba")), done.toString());
        assertEnded(pi, "end_posted");
    }

    @Test
    void invoiceExceptionsReachTheRightRole() {
        var pi = start("invoice_to_voucher", Map.of());
        run(Map.of("match", Map.of("exceptions", true, "exceptionOwner", "PURCHASER", "autoPost", false, "paymentType", "STANDARD")));
        complete("resolve_buyer", Map.of("accepted", true, "moreOpen", true, "exceptionOwner", "ACCOUNTANT"));  // a second difference belongs to accounting
        complete("resolve_ap", Map.of("accepted", true, "moreOpen", false));
        complete("review", Map.of());
        run(Map.of());
        assertEnded(pi, "end_posted");
        var dup = start("invoice_to_voucher", Map.of());
        run(Map.of("match", Map.of("exceptions", true, "exceptionOwner", "ACCOUNTANT", "autoPost", false, "paymentType", "STANDARD")));
        complete("resolve_ap", Map.of("accepted", false));
        run(Map.of());
        assertEnded(dup, "end_refused");
    }

    @Test
    void contractLoopsOverItsInstalments() {
        var pi = start("long_term_contract", Map.of());
        complete("draft_contract", Map.of());
        run(Map.of("check_contract", Map.of("budgetResult", "OK", "approvers", route("A", "B"))));
        for (String who : List.of("A", "B")) {
            assertEquals(who, task("approve_contract").getAssignee());
            complete("approve_contract", Map.of("approved", true));
        }
        var results = new HashMap<>(noInvoiceIssues());
        results.put("plan", Map.of("amendment", false, "byUse", false, "nextDueDate", "2020-01-01T00:00:00Z", "moreInstalments", false));
        var done = run(results);
        assertTrue(done.containsAll(List.of("timer", "await_invoice", "send_psft")), done.toString());
        assertEnded(pi, "end_contract");
    }

    /** In the program the arriving invoice brings byUse, here the plan sets it. */
    @Test
    void serviceByUseIsConfirmedBeforeTheInvoiceCheck() {
        var pi = start("long_term_contract", Map.of());
        complete("draft_contract", Map.of());
        run(Map.of("check_contract", Map.of("budgetResult", "OK", "approvers", route("A"))));
        complete("approve_contract", Map.of("approved", true));
        var results = new HashMap<>(noInvoiceIssues());
        results.put("plan", Map.of("amendment", false, "byUse", true, "nextDueDate", "2020-01-01T00:00:00Z", "moreInstalments", false));
        assertFalse(run(results).contains("send_psft"));
        complete("confirm_use", Map.of());
        assertTrue(run(results).contains("send_psft"));
        assertEnded(pi, "end_contract");
    }

    @Test
    void endingEarlyReleasesTheBudgetWithoutPersons() {
        var pi = start("early_end", Map.of("kind", "WITHDRAWN"));
        assertTrue(run(Map.of()).contains("release_rest"));
        assertEquals(0, engine.getRuntimeService().createProcessInstanceQuery().processInstanceId(pi.getId()).count());
    }

    @Test
    void contractChangeEndsAfterItsApproval() {
        var pi = start("long_term_contract", Map.of());
        complete("draft_contract", Map.of());
        run(Map.of("check_contract", Map.of("budgetResult", "OK", "approvers", route("A"))));
        complete("approve_contract", Map.of("approved", true));
        var done = run(Map.of("plan", Map.of("amendment", true)));
        assertFalse(done.contains("await_invoice"), done.toString());
        assertEnded(pi, "end_changed");
    }

    @Test
    void contractWithoutBudgetOrApprovalEndsEarly() {
        var blocked = start("long_term_contract", Map.of());
        complete("draft_contract", Map.of());
        run(Map.of("check_contract", Map.of("budgetResult", "BLOCKED", "approvers", route("A"))));
        assertEnded(blocked, "end_blocked");
        var declined = start("long_term_contract", Map.of());
        complete("draft_contract", Map.of());
        run(Map.of("check_contract", Map.of("budgetResult", "OK", "approvers", route("A", "B"))));
        complete("approve_contract", Map.of("approved", false));
        assertTrue(run(Map.of()).contains("release_contract"));
        assertEnded(declined, "end_declined");
    }

    @Test
    void supervisionRunsWithoutPersons() {
        var pi = start("supervision", Map.of());
        assertEquals(List.of("apply_substitutes", "run_controls", "compare_psft", "verify_chain"), run(Map.of()));
        assertEnded(pi, "end_daily");
        var hour = start("log_seal", Map.of());
        assertEquals(List.of("check_new", "anchor"), run(Map.of("check_new", Map.of("chainOk", true))));
        assertEnded(hour, "end_sealed");
    }

    @Test
    void substituteAcceptsOrDeclines() {
        var pi = start("substitution", Map.of("delegationId", "SB-1", "delegateId", "karen"));
        complete("name_substitute", Map.of());
        assertEquals("karen", engine.getTaskService().createTaskQuery().taskDefinitionKey("accept_substitute").singleResult().getAssignee());
        complete("accept_substitute", Map.of("accepted", true));
        assertEquals(List.of("activate"), run(Map.of()));
        assertEnded(pi, "end_active");
        var none = start("substitution", Map.of("delegationId", "SB-2", "delegateId", "karen"));
        complete("name_substitute", Map.of());
        complete("accept_substitute", Map.of("accepted", false));
        assertEnded(none, "end_declined");
    }

    @Test
    void pageIsConfirmedOrReturned() {
        var pi = start("paper_intake", Map.of("readingId", "RD-1"));
        assertEquals(List.of("recognise"), run(Map.of()));
        complete("check_reading", Map.of("confirmed", true));
        assertEnded(pi, "end_passed");
        var back = start("paper_intake", Map.of("readingId", "RD-2"));
        run(Map.of());
        complete("check_reading", Map.of("confirmed", false));
        assertEquals(List.of("send_back"), run(Map.of()));
        assertEnded(back, "end_returned");
    }

    @Test
    void findingIsReviewed() {
        var pi = start("finding_review", Map.of());
        complete("review_alert", Map.of("confirmed", true));
        complete("corrective", Map.of());
        assertEquals(List.of("record_conclusion"), run(Map.of()));
        assertEnded(pi, "end_finding");
        var none = start("finding_review", Map.of());
        complete("review_alert", Map.of("confirmed", false));
        run(Map.of());
        assertEnded(none, "end_finding");
    }

    @Test
    void purchaseChannelTable() throws Exception {
        DmnEngine dmn = DmnEngineConfiguration.createStandaloneInMemDmnEngineConfiguration().setDatabaseSchemaUpdate("true").setJdbcUrl("jdbc:h2:mem:dmn;DB_CLOSE_DELAY=-1").buildDmnEngine();
        try (InputStream in = Files.newInputStream(DIR.resolve("purchase_channel.dmn"))) {
            dmn.getDmnRepositoryService().createDeployment().addInputStream("purchase_channel.dmn", in).deploy();
        }
        Object[][] cases = {{true, 900000, "CATALOGUE"}, {false, 50000, "SOURCING"}, {false, 49999.99, "BUYER"}};
        for (Object[] c : cases) {
            var r = dmn.getDmnDecisionService().createExecuteDecisionBuilder().decisionKey("purchase_channel")
                .variable("underContract", c[0]).variable("totalEur", c[1]).executeWithSingleResult();
            assertEquals(c[2], r.get("channel"));
        }
    }
}

from src.pr_sentinel.models.blackboard import BlackBoard, LogicFile, PRFile, PRMeta
from src.pr_sentinel.phase1.tools.async_check import (
    async_check,
    detect_floating_promises_ts,
)


def test_detect_floating_promises_ts_direct():
    code = """
    export async function saveItem() {
        dispatchNotificationAsync(orderId);
    }
    """
    findings = detect_floating_promises_ts(code)
    assert len(findings) == 1
    assert "dispatchNotificationAsync" in findings[0]["call"]


def test_async_check_detects_floating_promise():
    meta = PRMeta(pr_id=1, base="main", head="feat", head_sha="111", author="dev")
    bb = BlackBoard(
        meta=meta,
        files=[
            PRFile(
                path="src/service.ts",
                status="modified",
                blob_sha="aaa",
                diff="""@@ -1,4 +1,5 @@
 function processOrder() {
+    dispatchNotificationAsync(orderId);
     return true;
 }
 """,
                language="typescript",
            )
        ],
        logic_files=[
            LogicFile(
                path="src/service.ts",
                by="ast",
                language="typescript",
                supports=["async_check"],
            )
        ],
    )

    res = async_check(bb, "src/service.ts")
    assert res["status"] == "ok"
    assert res["findings_count"] == 1
    assert len(bb.async_checks) == 1
    assert bb.async_checks[0].path == "src/service.ts"

    # Draft generated
    assert len(bb.comment_drafts) == 1
    assert bb.comment_drafts[0].category == "unhandled_async"
    assert "dispatchNotificationAsync" in bb.comment_drafts[0].issue


def test_async_check_passes_when_awaited():
    meta = PRMeta(pr_id=1, base="main", head="feat", head_sha="111", author="dev")
    bb = BlackBoard(
        meta=meta,
        files=[
            PRFile(
                path="src/service.ts",
                status="modified",
                blob_sha="aaa",
                diff="""@@ -1,4 +1,5 @@
 async function processOrder() {
+    await dispatchNotificationAsync(orderId);
     return true;
 }
 """,
                language="typescript",
            )
        ],
        logic_files=[
            LogicFile(
                path="src/service.ts",
                by="ast",
                language="typescript",
                supports=["async_check"],
            )
        ],
    )

    res = async_check(bb, "src/service.ts")
    assert res["status"] == "ok"
    assert res["findings_count"] == 0
    assert len(bb.async_checks) == 1
    assert len(bb.comment_drafts) == 0


def test_async_check_unsupported_language_fails():
    meta = PRMeta(pr_id=1, base="main", head="feat", head_sha="111", author="dev")
    bb = BlackBoard(
        meta=meta,
        files=[PRFile(path="src/calc.py", status="modified", blob_sha="1", diff="+pass", language="python")],
        logic_files=[LogicFile(path="src/calc.py", by="ast", language="python", supports=["ast_test_check"])],
    )

    res = async_check(bb, "src/calc.py")
    assert res["status"] == "error"
    assert "does not support async_check" in res["error"]

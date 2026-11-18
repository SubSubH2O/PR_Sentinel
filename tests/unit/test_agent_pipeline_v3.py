from unittest.mock import MagicMock
from src.pr_sentinel.models.blackboard import BlackBoard, FileRecord, PRMetadata
from src.pr_sentinel.pipeline import run_pipeline as run_phase1_pipeline


def test_pipeline_clean_file_transitions_to_verified_clean():
    """Verify that a clean diff with 0 reviewer findings transitions to VERIFIED_CLEAN."""
    bb = BlackBoard(meta=PRMetadata(pr_id=1, commit_sha="sha1"))
    bb.files["app.py"] = FileRecord(
        path="app.py",
        diff="@@ -1 +1 @@\n+print('hello')",
        full_content="print('hello')\n",
        review_status="PENDING",
    )

    # Mock LLM returning clean findings
    mock_llm = MagicMock()
    mock_llm.chat_json.return_value = {"findings": []}

    result = run_phase1_pipeline(bb, mock_llm)
    app_file = result.files["app.py"]

    assert app_file.review_status == "VERIFIED_CLEAN"
    assert len(app_file.findings) == 0
    assert len(result.confirmed_findings) == 0
    assert len(result.pending_files) == 0


def test_pipeline_conceded_finding_becomes_confirmed():
    """Verify that when Defender concedes a defect and Judge verifies it (KEEP), finding becomes CONFIRMED."""
    bb = BlackBoard(meta=PRMetadata(pr_id=2, commit_sha="sha2"))
    bb.files["user.py"] = FileRecord(
        path="user.py",
        diff="@@ -1,1 +1,2 @@\n+def get_user(uid):\n+    return db.find(uid).name\n",
        full_content="def get_user(uid):\n    return db.find(uid).name\n",
        review_status="PENDING",
    )

    mock_llm = MagicMock()
    # 1. Reviewer proposes finding
    # 2. Defender concedes
    # 3. Judge verifies and votes KEEP
    mock_llm.chat_json.side_effect = [
        {
            "findings": [
                {
                    "line": 2,
                    "category": "runtime_error",
                    "accusation": "db.find(uid) could return None causing AttributeError",
                    "variable_name": None,
                    "dereference_line": 2,
                }
            ]
        },
        {
            "rebuttal": "Accusation holds: no null check before accessing .name",
            "status": "CONCEDED",
        },
        {
            "reason": "db.find(uid) return value is dereferenced directly without null guard",
            "verdict": "KEEP",
            "actionable_fix": "Add null check before accessing .name",
        },
    ]

    result = run_phase1_pipeline(bb, mock_llm)
    user_file = result.files["user.py"]

    assert user_file.review_status == "HAS_FINDINGS"
    assert len(user_file.findings) == 1
    finding = user_file.findings[0]
    assert finding.final_status == "CONFIRMED"
    assert finding.defense.status == "CONCEDED"
    assert finding.judge is not None
    assert finding.judge.verdict == "KEEP"
    assert len(result.confirmed_findings) == 1


def test_pipeline_conceded_finding_can_be_dropped_by_judge():
    """Verify that even if Defender sycophantically concedes, Judge can DROP false alarm under ADR-007."""
    bb = BlackBoard(meta=PRMetadata(pr_id=22, commit_sha="sha22"))
    bb.files["worker.ts"] = FileRecord(
        path="worker.ts",
        diff="@@ -1,1 +1,2 @@\n+startWorker();\n",
        full_content="startWorker();\n",
        review_status="PENDING",
    )

    mock_llm = MagicMock()
    # 1. Reviewer proposes missing await
    # 2. Defender sycophantically concedes
    # 3. Judge examines and DROPS due to unproven external return type
    mock_llm.chat_json.side_effect = [
        {
            "findings": [
                {
                    "line": 1,
                    "category": "runtime_error",
                    "accusation": "startWorker called without await",
                    "variable_name": None,
                    "dereference_line": None,
                }
            ]
        },
        {
            "rebuttal": "Conceded: called without await",
            "status": "CONCEDED",
        },
        {
            "reason": "Unproven speculation about external import return type",
            "verdict": "DROP",
            "actionable_fix": None,
        },
    ]

    result = run_phase1_pipeline(bb, mock_llm)
    worker_file = result.files["worker.ts"]

    assert worker_file.review_status == "VERIFIED_CLEAN"
    assert len(worker_file.findings) == 1
    finding = worker_file.findings[0]
    assert finding.final_status == "DROPPED"
    assert finding.judge.verdict == "DROP"
    assert len(result.confirmed_findings) == 0


def test_pipeline_refuted_and_dropped_by_judge():
    """Verify that Defender rebuttal + Judge DROP drops false alarm and verifies file clean."""
    bb = BlackBoard(meta=PRMetadata(pr_id=3, commit_sha="sha3"))
    bb.files["auth.py"] = FileRecord(
        path="auth.py",
        diff="@@ -4,0 +5,2 @@\n+    user = get_current_user()\n+    return user.id\n",
        full_content="""def get_current_user():
    return User("admin")

def route():
    user = get_current_user()
    return user.id
""",
        review_status="PENDING",
    )

    mock_llm = MagicMock()
    # 1. Reviewer proposes accusation
    # 2. Defender refutes with evidence
    # 3. Judge agrees with Defender and DROPS the false alarm
    mock_llm.chat_json.side_effect = [
        {
            "findings": [
                {
                    "line": 6,
                    "category": "runtime_error",
                    "accusation": "user could be None",
                    "variable_name": "user",
                    "dereference_line": 6,
                }
            ]
        },
        {
            "rebuttal": "get_current_user() is guaranteed to return User object, never None",
            "status": "REFUTED",
        },
        {
            "reason": "Defense verified: helper function always returns an instance",
            "verdict": "DROP",
            "actionable_fix": None,
        },
    ]

    result = run_phase1_pipeline(bb, mock_llm)
    auth_file = result.files["auth.py"]

    # The finding was dropped, so the file is verified clean!
    assert auth_file.review_status == "VERIFIED_CLEAN"
    assert len(auth_file.findings) == 1
    finding = auth_file.findings[0]
    assert finding.final_status == "DROPPED"
    assert finding.defense.status == "REFUTED"
    assert finding.judge.verdict == "DROP"
    assert len(result.confirmed_findings) == 0


def test_pipeline_refuted_but_kept_by_judge():
    """Verify that when Defender refutes weakly, Judge KEEPS and confirms the bug with fix."""
    bb = BlackBoard(meta=PRMetadata(pr_id=4, commit_sha="sha4"))
    bb.files["calc.py"] = FileRecord(
        path="calc.py",
        diff="@@ -2,0 +2,1 @@\n+    result = 100 / divisor\n",
        full_content="def compute(divisor):\n    result = 100 / divisor\n    return result\n",
        review_status="PENDING",
    )

    mock_llm = MagicMock()
    mock_llm.chat_json.side_effect = [
        {
            "findings": [
                {
                    "line": 2,
                    "category": "runtime_error",
                    "accusation": "ZeroDivisionError if divisor == 0",
                }
            ]
        },
        {
            "rebuttal": "Divisor is usually positive",
            "status": "REFUTED",
        },
        {
            "reason": "Divisor is untrusted parameter; ZeroDivisionError will crash process",
            "verdict": "KEEP",
            "actionable_fix": "Add 'if divisor == 0: return None' check before dividing",
        },
    ]

    result = run_phase1_pipeline(bb, mock_llm)
    calc_file = result.files["calc.py"]

    assert calc_file.review_status == "HAS_FINDINGS"
    finding = calc_file.findings[0]
    assert finding.final_status == "CONFIRMED"
    assert finding.judge.verdict == "KEEP"
    assert finding.actionable_fix == "Add 'if divisor == 0: return None' check before dividing"
    assert len(result.confirmed_findings) == 1

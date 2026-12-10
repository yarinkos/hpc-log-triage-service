from app.schemas import Decision, ModelAnswer, Source

DISK_FULL = "1 node-D7 clusterfilesystem fdmn.full 1072762668 1 ServerFileSystem domain is full"
PSU_FAILURE = "2 node-7 node psu 1072762668 1 psu failure ambient=26"
HEALTHY = "3 node-7 node status 1072762668 1 running"


def action(runbook_id):
    return ModelAnswer(decision=Decision.ACTION, runbook_id=runbook_id, explanation="Because.")


def test_routine_event_does_not_call_the_model(service, models):
    result = service.triage(HEALTHY)
    assert (result.decision, result.source) == (Decision.ROUTINE, Source.RULE)
    assert models.proposals == 0


def test_action_cites_the_runbook_and_copies_its_steps(service, models):
    models.answer = action("RB-003")
    result = service.triage(DISK_FULL)
    assert (result.decision, result.source) == (Decision.ACTION, Source.MODEL)
    assert result.runbook is not None
    assert (result.runbook.id, result.runbook.version) == ("RB-003", 1)
    assert result.recommended_action is not None
    assert "Find the largest directories" in result.recommended_action


def test_model_only_sees_the_most_similar_runbooks(service, models):
    service.triage(DISK_FULL)
    assert len(models.seen_runbooks) == 2
    assert models.seen_runbooks[0] == "RB-003"


def test_action_without_a_runbook_goes_to_a_person(service, models):
    models.answer = action(None)
    result = service.triage(DISK_FULL)
    assert (result.decision, result.source) == (Decision.HUMAN_REVIEW, Source.GUARDRAIL)
    assert result.recommended_action is None


def test_made_up_runbook_goes_to_a_person(service, models):
    models.answer = action("RB-999")
    result = service.triage(DISK_FULL)
    assert (result.decision, result.source) == (Decision.HUMAN_REVIEW, Source.GUARDRAIL)


def test_runbook_for_another_component_goes_to_a_person(service, models):
    # RB-001 is about switch modules, and its text also matches temperature words.
    line = "4 node-7 node temphigh 1072762668 1 temp high threshold exceeded"
    models.answer = action("RB-001")
    result = service.triage(line)
    assert "RB-001" in models.seen_runbooks
    assert (result.decision, result.source) == (Decision.HUMAN_REVIEW, Source.GUARDRAIL)


def test_model_failure_goes_to_a_person(service, models):
    models.error = TimeoutError("too slow")
    result = service.triage(PSU_FAILURE)
    assert (result.decision, result.source) == (Decision.HUMAN_REVIEW, Source.FALLBACK)


def test_unknown_format_goes_to_a_person(service, models):
    result = service.triage("this is not an HPC log line")
    assert (result.decision, result.source) == (Decision.HUMAN_REVIEW, Source.GUARDRAIL)
    assert models.proposals == 0

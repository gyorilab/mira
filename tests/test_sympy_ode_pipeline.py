from types import SimpleNamespace

from mira.sources.sympy_ode.agent_pipeline import (
    PhaseResult,
    ExtractionResult,
    CorrectionResult,
    PipelineResult,
    execute_template_model_from_sympy_odes,
)


def test_phase_result_success():
    assert PhaseResult().success
    assert PhaseResult(status="complete").success
    assert not PhaseResult(status="failed", error="boom").success


def test_final_ode_str_prefers_correction():
    result = PipelineResult(
        extraction=ExtractionResult(ode_str="extracted"),
        correction=CorrectionResult(ode_str="corrected"),
    )
    assert result.final_ode_str == "corrected"


def test_final_ode_str_falls_back_to_extraction():
    result = PipelineResult(
        extraction=ExtractionResult(ode_str="extracted"),
        correction=CorrectionResult(status="failed", error="boom"),
    )
    assert result.final_ode_str == "extracted"


def test_final_ode_str_extraction_only():
    result = PipelineResult(extraction=ExtractionResult(ode_str="extracted"))
    assert result.final_ode_str == "extracted"


def test_final_ode_str_none_when_extraction_failed():
    result = PipelineResult(
        extraction=ExtractionResult(status="failed", error="boom")
    )
    assert result.final_ode_str is None


def test_final_ode_str_none_when_empty():
    assert PipelineResult().final_ode_str is None


class FakeClient:
    def __init__(self, reply=None):
        self.reply = reply
        self.prompts = []

    def run_chat_completion(self, prompt):
        self.prompts.append(prompt)
        return SimpleNamespace(message=SimpleNamespace(content=self.reply))


SI_ODES = """import sympy
t = sympy.symbols("t")
S, I = sympy.symbols("S I", cls=sympy.Function)
b = sympy.symbols("b")
odes = [sympy.Eq(S(t).diff(t), -b * S(t) * I(t)),
        sympy.Eq(I(t).diff(t), b * S(t) * I(t))]"""


def build(ode_str, client):
    ode = PipelineResult(extraction=ExtractionResult(ode_str=ode_str))
    return execute_template_model_from_sympy_odes(
        ode, attempt_grounding=False, client=client)


def test_empty_odes_give_no_model():
    client = FakeClient(reply=SI_ODES)
    ode_str = 'import sympy\nt = sympy.symbols("t")\nodes = []'
    assert build(ode_str, client) is None
    assert not client.prompts


def test_odes_give_model():
    client = FakeClient()
    tm = build(SI_ODES, client)
    assert len(tm.templates) == 1
    assert not client.prompts


def test_invalid_odes_are_corrected():
    client = FakeClient(reply=SI_ODES)
    ode_str = SI_ODES.replace("S(t).diff(t)", "S(t)")
    tm = build(ode_str, client)
    assert len(tm.templates) == 1
    assert len(client.prompts) == 1

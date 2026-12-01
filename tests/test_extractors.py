import sys
import types

from mira.sources.sympy_ode.agent_pipeline import \
    ExtractionResult, GroundingResult, PipelineResult
from mira.sources.sympy_ode.extractors import base
from mira.sources.sympy_ode.extractors.glmocr_hf import GlmOcrHfExtractor


def make_extractor(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "glmocr",
                        types.SimpleNamespace(GlmOcr=None))
    package = tmp_path / "PMC1"
    package.mkdir()
    (package / "PMC1.nxml").touch()
    (package / "PMC1.pdf").touch()
    supplementary = package / "PMC1_combined_supplementary.pdf"
    supplementary.touch()
    out_dir = tmp_path / "glmocr_selfhosted"
    out_dir.mkdir()
    (out_dir / "1.md").write_text("$$main$$")
    (out_dir / "1_supplementary.md").write_text("$$supp$$")
    extractor = GlmOcrHfExtractor("1", "PMC1", tmp_path)
    extractor._supplementary_pdf_file = supplementary
    extractor._supplementary_pdf_searched = True
    return extractor


def test_main_pdf_reads_pmid_output(tmp_path, monkeypatch):
    extractor = make_extractor(tmp_path, monkeypatch)
    assert extractor.output_name == "1"
    assert "main" in extractor.get_pipeline_inputs()["text_content"]


def test_supplementary_retry_reads_supplementary_output(tmp_path,
                                                        monkeypatch):
    extractor = make_extractor(tmp_path, monkeypatch)
    texts = []
    monkeypatch.setattr(
        base, "run_multi_agent_pipeline",
        lambda client, **kwargs: texts.append(kwargs["text_content"]))
    extractor._extract_with_supplementary(None, None)
    assert "supp" in texts[0]
    assert "main" not in texts[0]
    assert extractor.output_name == "1"


def test_supplementary_retry_returns_found_odes(tmp_path, monkeypatch):
    extractor = make_extractor(tmp_path, monkeypatch)
    found = PipelineResult(
        extraction=ExtractionResult(ode_str="odes = [...]"),
        grounding=GroundingResult(concepts={"S": {}}))
    empty = PipelineResult(extraction=ExtractionResult(ode_str=None))
    original = PipelineResult()
    for retry, expected in [(found, found), (empty, original)]:
        monkeypatch.setattr(base, "run_multi_agent_pipeline",
                            lambda client, **kwargs: retry)
        assert extractor._extract_with_supplementary(None, original) \
            is expected

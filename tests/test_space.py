"""The live service. Everything runs from the packed folder, as it would on Hugging Face."""

import json
import re
import subprocess
import sys

import pytest

from fieldline import extract as x
from fieldline.cli import main
from fieldline.export import write_space
from fieldline.schema import Extraction

TEXT = x.EXAMPLES[1][0]
GOOD = json.dumps(x.EXAMPLES[1][1])


@pytest.fixture(scope="module")
def pack(tmp_path_factory):
    folder = tmp_path_factory.mktemp("space") / "space"
    write_space(folder)
    return folder


def ask(pack, text, raw=GOOD):
    """Call answer() in a fresh Python that can only see the packed folder's own code."""
    code = (
        "import json, sys; sys.path.insert(0, sys.argv[1]); import app, fieldline, run_extract\n"
        "assert all(m.__file__.startswith(sys.argv[1]) for m in (app, fieldline, run_extract))\n"
        "text, raw = json.load(sys.stdin); seen = []\n"
        "try: out = app.answer(text, lambda batch: seen.append(batch) or [raw])\n"
        "except ValueError as e: out = {'refused': str(e)}\n"
        "print(json.dumps([out, seen]))"
    )
    done = subprocess.run(
        [sys.executable, "-I", "-c", code, str(pack.resolve())],
        input=json.dumps([text, raw]), capture_output=True, text=True, cwd=pack,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_pack_holds_only_what_the_service_needs(pack):
    files = {str(f.relative_to(pack)) for f in pack.rglob("*") if f.is_file()}
    assert files == {
        "README.md", "requirements.txt", "app.py", "run_extract.py",
        "fieldline/__init__.py", "fieldline/schema.py", "fieldline/extract.py",
    }


def test_answers_with_the_measured_prompt_and_exact_quotes(pack):
    out, seen = ask(pack, TEXT)
    assert set(out) == {"extraction", "extraction_error"} and out["extraction_error"] is None
    quote = Extraction.model_validate(out["extraction"]).problem_codes[0].quote
    assert TEXT[quote.start : quote.end] == quote.text
    assert seen == [[x.build_messages(TEXT)]]


@pytest.mark.parametrize("raw,error", [("sorry", "invalid_json"), ('{"problem_codes": []}', "invalid_schema")])
def test_a_bad_model_answer_is_reported_not_hidden(pack, raw, error):
    assert ask(pack, TEXT, raw)[0] == {"extraction": None, "extraction_error": error}


@pytest.mark.parametrize("text", [None, "", "short", " " * 50, "A" * 4001])
def test_refuses_wrong_lengths_without_using_the_model(pack, text):
    out, seen = ask(pack, text)
    assert "20 to 4,000" in out["refused"] and seen == []


@pytest.mark.parametrize("text", ["A" * 20, "A" * 4000])
def test_accepts_the_limits(pack, text):
    assert "refused" not in ask(pack, text)[0]


def test_settings_page_and_pins(pack):
    readme = (pack / "README.md").read_text()
    head = readme.split("---")[1]
    assert "sdk: gradio" in head and "app_file: app.py" in head and re.search(r"sdk_version: \d+\.\d+\.\d+", head)
    assert "private or patient information" in readme
    needs = (pack / "requirements.txt").read_text().split()
    assert all("==" in n for n in needs) and {n.split("==")[0] for n in needs} >= {"torch", "transformers", "accelerate"}


def test_leaves_a_folder_that_is_not_its_own_alone(tmp_path):
    (tmp_path / "keep.txt").write_text("mine")
    with pytest.raises(ValueError, match="left alone"):
        write_space(tmp_path)
    assert (tmp_path / "keep.txt").read_text() == "mine"


def test_packing_again_removes_old_files(tmp_path):
    out = tmp_path / "space"
    write_space(out)
    (out / "old.py").write_text("")
    write_space(out)
    assert not (out / "old.py").exists()


def test_the_command_writes_the_folder(tmp_path, capsys):
    assert main(["space-pack", "--out", str(tmp_path / "space")]) == 0
    assert (tmp_path / "space" / "app.py").exists()

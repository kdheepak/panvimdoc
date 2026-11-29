from __future__ import annotations

import subprocess
import tempfile
import time
from pathlib import Path

import pytest  # pyright: ignore[reportMissingImports]
from pydantic import BaseModel, ConfigDict, TypeAdapter

ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = Path(__file__).resolve().parent
CASES_PATH = TESTS_DIR / "fixtures" / "render_cases.json"
TEST_DATE = "2026 April 12"


class RenderOptions(BaseModel):
    model_config = ConfigDict(frozen=True)

    toc: bool
    dedup_subheadings: bool
    treesitter: bool
    demojify: bool
    description: str | None
    vimversion: str
    ignore_rawblocks: bool
    shift_heading_level_by: int
    increment_heading_level_by: int
    doc_mapping: bool
    doc_mapping_project_name: bool


class RenderCase(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    input: str
    expected: str
    options: RenderOptions

    @property
    def input_path(self) -> Path:
        return TESTS_DIR / self.input

    @property
    def expected_path(self) -> Path:
        return TESTS_DIR / self.expected


DEFAULT_RENDER_OPTIONS = RenderOptions(
    toc=True,
    dedup_subheadings=False,
    treesitter=True,
    demojify=False,
    description="Test Description",
    vimversion="NVIM v0.8.0",
    ignore_rawblocks=True,
    shift_heading_level_by=0,
    increment_heading_level_by=0,
    doc_mapping=True,
    doc_mapping_project_name=True,
)


def load_render_cases() -> list[RenderCase]:
    return TypeAdapter(list[RenderCase]).validate_json(
        CASES_PATH.read_text(encoding="utf-8")
    )


def metadata_arg(key: str, value: str | bool | int) -> str:
    rendered = str(value).lower() if isinstance(value, bool) else str(value)
    return f"--metadata={key}:{rendered}"


def current_neovim_version() -> str:
    completed = subprocess.run(
        ["nvim", "--version"],
        cwd=ROOT,
        capture_output=True,
        check=False,
        text=True,
    )
    if completed.returncode != 0:
        raise AssertionError(f"nvim --version failed:\n{completed.stderr}")
    first_line = completed.stdout.splitlines()[0]
    if "-dev" in first_line:
        return first_line.split("-dev", maxsplit=1)[0]
    return first_line


def render_markdown(markdown: str, options: RenderOptions) -> str:
    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir_path = Path(tmpdir)
        input_path = tmpdir_path / "input.md"
        output_path = tmpdir_path / "output.txt"
        input_path.write_text(markdown, encoding="utf-8")

        command = [
            "pandoc",
            "--citeproc",
            f"--shift-heading-level-by={options.shift_heading_level_by}",
            metadata_arg("project", "test"),
            metadata_arg("vimversion", options.vimversion),
            metadata_arg("toc", options.toc),
            metadata_arg("dedupsubheadings", options.dedup_subheadings),
            metadata_arg("treesitter", options.treesitter),
            metadata_arg("ignorerawblocks", options.ignore_rawblocks),
            metadata_arg("incrementheadinglevelby", options.increment_heading_level_by),
            metadata_arg("docmappingproject", options.doc_mapping_project_name),
            metadata_arg("docmapping", options.doc_mapping),
            metadata_arg("date", TEST_DATE),
            f"--lua-filter={ROOT / 'scripts' / 'skip-blocks.lua'}",
            f"--lua-filter={ROOT / 'scripts' / 'include-files.lua'}",
        ]
        if options.description is not None:
            command.append(metadata_arg("description", options.description))
        if options.demojify:
            command.extend(
                [
                    f"--data-dir={ROOT / 'lib'}",
                    f"--lua-filter={ROOT / 'scripts' / 'remove-emojis.lua'}",
                ]
            )
        command.extend(
            [
                "-t",
                str(ROOT / "scripts" / "panvimdoc.lua"),
                str(input_path),
                "-o",
                str(output_path),
            ]
        )

        completed = subprocess.run(
            command,
            cwd=ROOT,
            capture_output=True,
            check=False,
            text=True,
        )
        if completed.returncode != 0:
            raise AssertionError(
                f"pandoc failed for {input_path.name}\nstdout:\n{completed.stdout}\nstderr:\n{completed.stderr}"
            )
        return output_path.read_text(encoding="utf-8")


RENDER_CASES = load_render_cases()


@pytest.mark.parametrize("case", RENDER_CASES, ids=[case.name for case in RENDER_CASES])
def test_render_cases(case: RenderCase) -> None:
    actual = render_markdown(case.input_path.read_text(encoding="utf-8"), case.options)
    expected = case.expected_path.read_text(encoding="utf-8")
    assert actual == expected


def test_help_usage() -> None:
    completed = subprocess.run(
        [str(ROOT / "panvimdoc.sh"), "-h"],
        cwd=ROOT,
        capture_output=True,
        check=False,
        text=True,
    )
    assert completed.returncode == 0, completed.stderr
    assert "Usage:" in completed.stdout
    assert "Arguments:" in completed.stdout


def test_render_uses_current_neovim_version_when_vimversion_is_empty() -> None:
    actual = render_markdown(
        "# panvimdoc\n",
        DEFAULT_RENDER_OPTIONS.model_copy(
            update={"description": None, "vimversion": ""}
        ),
    )
    lines = actual.splitlines()
    assert lines[0] == "*test.txt*"
    assert lines[1].endswith(
        f"For {current_neovim_version()}    Last change: {TEST_DATE}"
    )


def test_panvimdoc_shell_uses_current_neovim_version_when_vimversion_is_omitted() -> (
    None
):
    project_name = "test-current-neovim"
    output_path = ROOT / "doc" / f"{project_name}.txt"

    with tempfile.TemporaryDirectory() as tmpdir:
        input_path = Path(tmpdir) / "input.md"
        input_path.write_text("# panvimdoc\n", encoding="utf-8")

        if output_path.exists():
            output_path.unlink()

        completed = subprocess.run(
            [
                str(ROOT / "panvimdoc.sh"),
                "--project-name",
                project_name,
                "--input-file",
                str(input_path),
                "--toc",
                "true",
                "--description",
                "",
                "--dedup-subheadings",
                "false",
                "--treesitter",
                "true",
                "--ignore-rawblocks",
                "true",
                "--doc-mapping",
                "true",
                "--doc-mapping-project-name",
                "true",
                "--demojify",
                "false",
                "--shift-heading-level-by",
                "0",
                "--increment-heading-level-by",
                "0",
                "--scripts-dir",
                str(ROOT / "scripts"),
            ],
            cwd=ROOT,
            capture_output=True,
            check=False,
            text=True,
        )
        try:
            assert completed.returncode == 0, completed.stderr
            actual = output_path.read_text(encoding="utf-8")
        finally:
            if output_path.exists():
                output_path.unlink()

    lines = actual.splitlines()
    assert lines[0] == f"*{project_name}.txt*"
    assert f"For {current_neovim_version()}    Last change:" in lines[1]


def run_panvimdoc_shell(
    workdir: Path, *args: str, markdown: str = "# panvimdoc\n"
) -> list[str]:
    input_path = workdir / "input.md"
    input_path.write_text(markdown, encoding="utf-8")
    (workdir / "doc").mkdir()

    completed = subprocess.run(
        [
            str(ROOT / "panvimdoc.sh"),
            "--project-name",
            "test",
            "--input-file",
            str(input_path),
            "--vim-version",
            "NVIM v0.8.0",
            "--description",
            "Test Description",
            "--scripts-dir",
            str(ROOT / "scripts"),
            *args,
        ],
        cwd=workdir,
        capture_output=True,
        check=False,
        text=True,
    )
    assert completed.returncode == 0, completed.stderr
    return (workdir / "doc" / "test.txt").read_text(encoding="utf-8").splitlines()


def test_shifted_include_does_not_add_vimdoc_attributes_to_html(tmp_path):
    (tmp_path / "keymap.md").write_text("## Presets\n", encoding="utf-8")

    completed = subprocess.run(
        ["pandoc", "-L", str(ROOT / "scripts" / "include-files.lua"), "-t", "html"],
        cwd=tmp_path,
        input="```{.include shift-heading-level-by=1}\nkeymap.md\n```\n",
        capture_output=True,
        check=True,
        text=True,
    )

    assert completed.stdout.strip() == '<h3 id="presets">Presets</h3>'


def test_panvimdoc_shell_omits_the_date_when_no_date_is_true() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        lines = run_panvimdoc_shell(Path(tmpdir), "--no-date", "true")

    assert lines[1] == "For NVIM v0.8.0".rjust(78)


def test_panvimdoc_shell_omits_the_version_when_no_vim_version_is_true() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        lines = run_panvimdoc_shell(Path(tmpdir), "--no-vim-version", "true")

    assert lines[1] == f"Last change: {time.strftime('%Y %B %d')}".rjust(78)


def test_panvimdoc_shell_omits_the_subtitle_when_neither_is_wanted() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        lines = run_panvimdoc_shell(
            Path(tmpdir), "--no-vim-version", "true", "--no-date", "true"
        )

    assert lines[0].startswith("*test.txt*")
    assert lines[1] == ""


def test_panvimdoc_shell_keeps_the_footer_by_default() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        lines = run_panvimdoc_shell(Path(tmpdir))

    assert lines[-3:] == [
        "Generated by panvimdoc <https://github.com/kdheepak/panvimdoc>",
        "",
        "vim:tw=78:ts=8:noet:ft=help:norl:",
    ]


def test_panvimdoc_shell_omits_the_footer_when_no_footer_is_true() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        lines = run_panvimdoc_shell(Path(tmpdir), "--no-footer", "true")

    assert not any(line.startswith("Generated by panvimdoc") for line in lines)
    assert lines[-1] == "vim:tw=78:ts=8:noet:ft=help:norl:"


NUMBERING_MARKDOWN = "# First\n\n![logo](logo.png)\n\n# Second\n"


def test_panvimdoc_shell_numbers_level_one_headings_by_default() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        lines = run_panvimdoc_shell(Path(tmpdir), markdown=NUMBERING_MARKDOWN)

    assert "1. First".ljust(78 - len("|test-first|")) + "|test-first|" in lines
    assert "1. First".ljust(78 - len("*test-first*")) + "*test-first*" in lines
    assert "2. Second".ljust(78 - len("*test-second*")) + "*test-second*" in lines
    assert "3. Links".ljust(78 - len("*test-links*")) + "*test-links*" in lines


def test_panvimdoc_shell_omits_heading_numbers_when_no_heading_numbers_is_true() -> (
    None
):
    with tempfile.TemporaryDirectory() as tmpdir:
        lines = run_panvimdoc_shell(
            Path(tmpdir),
            "--no-heading-numbers",
            "true",
            markdown=NUMBERING_MARKDOWN,
        )

    assert "First".ljust(78 - len("|test-first|")) + "|test-first|" in lines
    assert "First".ljust(78 - len("*test-first*")) + "*test-first*" in lines
    assert "Second".ljust(78 - len("*test-second*")) + "*test-second*" in lines
    assert "Links".ljust(78 - len("*test-links*")) + "*test-links*" in lines
    assert not any(
        line.startswith(("1. First", "2. Second", "3. Links")) for line in lines
    )

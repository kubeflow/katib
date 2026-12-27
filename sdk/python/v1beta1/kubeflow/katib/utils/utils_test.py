import shutil
import subprocess

import pytest
from kubeflow.katib.utils import utils


@pytest.mark.parametrize(
    "pip_index_urls, expected",
    [
        (["https://pypi.org/simple"], "--index-url https://pypi.org/simple"),
        (
            ["https://pypi.org/simple", "https://private-repo.com/simple"],
            "--index-url https://pypi.org/simple --extra-index-url https://private-repo.com/simple",
        ),
        (
            [
                "https://pypi.org/simple",
                "https://private-repo.com/simple",
                "https://another-repo.com/simple",
            ],
            "--index-url https://pypi.org/simple --extra-index-url https://private-repo.com/simple "
            "--extra-index-url https://another-repo.com/simple",
        ),
    ],
)
def test_format_pip_index_urls(pip_index_urls, expected):
    assert utils.format_pip_index_urls(pip_index_urls) == expected


def _pip_args_from_script(script, tmp_path):
    """Run the install script with a stub python3 and return the args pip gets."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    args_file = tmp_path / "args"
    stub = bin_dir / "python3"
    stub.write_text(f'#!/bin/sh\nfor a in "$@"; do echo "$a"; done > "{args_file}"\n')
    stub.chmod(0o755)
    (bin_dir / "pip").write_text("#!/bin/sh\nexit 0\n")
    (bin_dir / "pip").chmod(0o755)
    work_dir = tmp_path / "work"
    work_dir.mkdir()
    env = {"PATH": f"{bin_dir}:/usr/bin:/bin"}
    result = subprocess.run(
        ["bash", "-c", script], cwd=work_dir, env=env, capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr
    assert list(work_dir.iterdir()) == [], "the script wrote files via a redirect"
    return args_file.read_text().splitlines()


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
@pytest.mark.parametrize(
    "packages_to_install, pip_index_urls",
    [
        (["torch>=2.0", "numpy<2", "pandas"], ["https://pypi.org/simple"]),
        (["transformers[torch]==4.40.0", "peft >= 0.10"], ["https://pypi.org/simple"]),
        (["pandas"], ["https://pypi.org/simple", "https://example.com/simple?a=1&b=2"]),
    ],
)
def test_get_script_for_python_packages_passes_each_value_to_pip(
    packages_to_install, pip_index_urls, tmp_path
):
    script = utils.get_script_for_python_packages(packages_to_install, pip_index_urls)

    pip_args = _pip_args_from_script(script, tmp_path)

    assert pip_args[-len(packages_to_install) :] == packages_to_install
    assert pip_args.count("--index-url") == 1
    assert pip_args[pip_args.index("--index-url") + 1] == pip_index_urls[0]
    for url in pip_index_urls[1:]:
        assert pip_args[pip_args.index(url) - 1] == "--extra-index-url"

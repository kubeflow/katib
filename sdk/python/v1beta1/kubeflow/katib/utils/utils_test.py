from unittest.mock import mock_open, patch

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


def test_namespace_helpers_when_service_account_namespace_is_missing():
    """/var/run/secrets/kubernetes.io/ can exist without the namespace file, for
    example on a node or in a Pod that does not mount the ServiceAccount token."""
    with patch("os.path.isdir", return_value=True), patch(
        "os.path.isfile", return_value=False
    ), patch("builtins.open", side_effect=FileNotFoundError):
        assert utils.is_running_in_k8s() is False
        assert utils.get_default_target_namespace() == "default"


def test_namespace_helpers_in_cluster():
    with patch("os.path.isdir", return_value=True), patch(
        "os.path.isfile", return_value=True
    ), patch("builtins.open", mock_open(read_data="team-a")):
        assert utils.is_running_in_k8s() is True
        assert utils.get_default_target_namespace() == "team-a"

from job_applier.runtime_environment import RuntimeEnvironment


class TestRuntimeEnvironment:
    def test_detects_docker_by_its_marker_file(self, tmp_path):
        marker = tmp_path / ".dockerenv"
        marker.touch()

        assert RuntimeEnvironment(marker).in_container()

    def test_runs_outside_docker_without_the_marker(self, tmp_path):
        assert not RuntimeEnvironment(tmp_path / ".dockerenv").in_container()

    def test_names_the_environment(self, tmp_path):
        marker = tmp_path / ".dockerenv"
        assert RuntimeEnvironment(marker).name == "computador"

        marker.touch()

        assert RuntimeEnvironment(marker).name == "docker"

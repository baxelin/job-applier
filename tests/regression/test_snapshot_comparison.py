from job_applier.regression.snapshot_comparison import SnapshotComparison, SnapshotFile


class TestSnapshotComparison:
    def test_identical_snapshots_have_no_differences(self):
        snapshot = {"vagas": {"a": {"aderencia": 50}}}

        assert SnapshotComparison(snapshot, snapshot).differences() == []

    def test_reports_changed_values_by_path(self):
        before = {"vagas": {"a": {"aderencia": 50, "foco": ["dev"]}}}
        after = {"vagas": {"a": {"aderencia": 60, "foco": ["dev"]}}}

        assert SnapshotComparison(before, after).differences() == ["vagas > a > aderencia: 50 -> 60"]

    def test_reports_removed_and_new_keys(self):
        before = {"respostas": {"p1": {}, "p2": {}}}
        after = {"respostas": {"p2": {}, "p3": {}}}

        assert SnapshotComparison(before, after).differences() == [
            "respostas > p1: removido",
            "respostas > p3: novo",
        ]

    def test_multiline_text_shows_only_the_changed_lines(self):
        before = {"html": "<p>a</p>\n<p>b</p>\n<p>c</p>"}
        after = {"html": "<p>a</p>\n<p>B</p>\n<p>c</p>"}

        assert SnapshotComparison(before, after).differences() == ["html:\n    -<p>b</p>\n    +<p>B</p>"]

    def test_long_values_are_shortened(self):
        difference = SnapshotComparison({"x": "a" * 500}, {"x": "b"}).differences()[0]

        assert len(difference) < 300
        assert difference.endswith('-> "b"')


class TestSnapshotFile:
    def test_saves_and_loads_with_accents(self, tmp_path):
        file = SnapshotFile(tmp_path / "regressao" / "base.json")

        file.save({"titulo": "Estágio em Programação"})

        assert file.exists()
        assert file.load() == {"titulo": "Estágio em Programação"}

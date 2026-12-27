from seed_workspace import seed


def test_pvc_seed_never_overwrites_edited_notebooks(tmp_path):
    source, destination = tmp_path / "image", tmp_path / "work"
    source.mkdir()
    (source / "notebook.ipynb").write_text("image version")
    assert seed(source, destination)
    (destination / "notebook.ipynb").write_text("user edits")
    assert not seed(source, destination)
    assert (destination / "notebook.ipynb").read_text() == "user edits"

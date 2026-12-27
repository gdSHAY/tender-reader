from stop import is_our_service


def test_stop_matches_only_isolated_interpreter_and_entrypoint(tmp_path):
    ours = str(tmp_path / ".venv/Scripts/python.exe")
    assert is_our_service({"cmdline":[ours,"run.py","--no-browser"],"cwd":str(tmp_path)},tmp_path)
    assert not is_our_service({"cmdline":[ours,"other.py"],"cwd":str(tmp_path)},tmp_path)
    assert not is_our_service({"cmdline":[ours,"-c","run.py"],"cwd":str(tmp_path)},tmp_path)
    assert not is_our_service({"cmdline":["C:/other/python.exe","run.py"],"cwd":str(tmp_path)},tmp_path)
    assert not is_our_service({"cmdline":[ours,"run.py"],"cwd":str(tmp_path / "other")},tmp_path)
    assert not is_our_service({"cmdline":None,"cwd":None},tmp_path)


def test_workbench_stop_is_separate(tmp_path):
    ours=str(tmp_path / ".venv/Scripts/python.exe")
    service={"cmdline":[ours,"-B","run.py","--workbench","--port","8767"],"cwd":str(tmp_path)}
    assert is_our_service(service,tmp_path,workbench=True)
    assert not is_our_service(service,tmp_path)
    assert not is_our_service({"cmdline":[ours,"run.py"],"cwd":str(tmp_path)},tmp_path,workbench=True)

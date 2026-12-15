from custom_components.docker_monitor.container_filter import matches_container


def test_container_name_patterns():
    assert matches_container("switchboard-core", "", "")
    assert matches_container("switchboard-core", " switchboard-*, redis ", "")
    assert not matches_container("nginx", "switchboard-*", "")
    assert not matches_container("switchboard-worker", "*", "*-worker")
    assert matches_container("redis", " , ", "nginx")

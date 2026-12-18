from fastapi.testclient import TestClient

from golddesign.api.app import app


def test_system_metrics_endpoint_returns_real_cpu_ram_and_explicit_gpu_state():
    with TestClient(app) as client:
        response = client.get('/api/system/metrics')

    assert response.status_code == 200
    data = response.json()
    assert isinstance(data['cpu_percent'], (int, float))
    assert 0 <= data['cpu_percent'] <= 100
    assert isinstance(data['ram_percent'], (int, float))
    assert 0 <= data['ram_percent'] <= 100
    assert isinstance(data['gpu_available'], bool)
    assert 'gpu_percent' in data
    assert 'gpu_temperature_c' in data
    assert isinstance(data['info'], dict)
    assert 'سیستمعامل' not in data['info']
    assert 'سیستم‌عامل' in data['info']


def test_core_monitor_script_is_scoped_to_avoid_global_log_collision():
    from pathlib import Path

    project_root = Path(__file__).resolve().parents[2]
    script = (project_root / 'frontend' / 'assets' / 'js' / 'core-monitor.js').read_text(encoding='utf-8')
    assert script.startswith('/* اجرای مانیتور در محدوده مستقل')
    assert '\n(()=>{' in script[:160]
    assert script.rstrip().endswith('})();')

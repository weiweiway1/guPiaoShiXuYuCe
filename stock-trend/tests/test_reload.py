"""使用内存中的注册表模拟重载，不启动服务器或访问数据库。"""
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from unittest import TestCase, mock

spec = spec_from_file_location("stock_model_service", Path(__file__).resolve().parents[1] / "model-service" / "main.py")
service = module_from_spec(spec)
spec.loader.exec_module(service)


class ReloadTests(TestCase):
    def setUp(self):
        service._MODELS.clear()
        service._MODELS["old"] = {}
        service._RELOADING["state"] = "idle"

    def test_wait_returns_after_swap(self):
        with mock.patch.object(service, "_active_registry", return_value=[]):
            reply = service.reload_models(wait=True)
        self.assertEqual(reply["data"]["state"], "ok")
        self.assertEqual(service._MODELS, {})

    def test_failed_registry_read_keeps_last_models(self):
        with mock.patch.object(service, "_active_registry", side_effect=RuntimeError("offline")), \
                self.assertLogs("model-service", level="ERROR"), \
                self.assertRaises(service.HTTPException) as exc:
            service.reload_models(wait=True)
        self.assertEqual(exc.exception.status_code, 503)
        self.assertIn("old", service._MODELS)

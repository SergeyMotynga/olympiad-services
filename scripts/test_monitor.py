import unittest

from monitor import evaluate


class MonitoringTest(unittest.TestCase):
    def test_control_limits_and_drift(self):
        normal = [9.0, 11.0] * 10
        self.assertIn("Сбор", evaluate(normal[:5])[0])
        self.assertEqual(evaluate(normal + [10])[0], "В норме")
        self.assertIn("Шухарт", evaluate(normal + [30])[0])
        self.assertIn("Сдвиг", evaluate(normal + [12] * 8)[0])
        self.assertIn("Недоступен", evaluate(normal + [None])[0])

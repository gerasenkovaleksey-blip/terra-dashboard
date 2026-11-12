import io
import unittest
from unittest.mock import patch

import pandas as pd

from data import loader


def workbook_bytes(banner):
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        rows = [] if banner is None else [[banner, None, None, None, None, None]]
        rows += [
            ["Поток", "Дата", "Занятие", "Количество учеников в школе",
             "Количество сданных форм", "Процент выполнения"],
            [41, "24.10.2026", 1, 15, 15, 1],
            [41, "28.10.2026", 2, 14, 14, 1],
            [41, "04.11.2026", 3, 12, 12, 1],
            [41, "11.11.2026", 4, 12, 12, 1],
        ]
        pd.DataFrame(rows).to_excel(
            writer, sheet_name="МИНУТКА_ДАРОВАНИЯ", header=False, index=False
        )
        fine_rows = [] if banner is None else [[banner, None, None, None]]
        fine_rows += [
            ["Поток", "Причина штрафа", "Сумма штрафа", "Сумма погашения"],
            [41, "Опоздание", 500, 300],
        ]
        pd.DataFrame(fine_rows).to_excel(
            writer, sheet_name="ШТРАФЫ", header=False, index=False
        )
    return output.getvalue()


class SchoolHeadersTest(unittest.TestCase):
    def test_stream_banner_does_not_hide_current_lessons_or_fines(self):
        with patch.object(loader, "_load_workbook", return_value=workbook_bytes("38 поток")):
            lessons = loader.load_minutka.__wrapped__("fixture")
            fines = loader.load_fines.__wrapped__("fixture")
        metrics = loader.school_metrics(lessons, fines, 41)
        self.assertEqual(lessons["Занятие"].tolist(), [1, 2, 3, 4])
        self.assertEqual(metrics["first_lesson_students"], 15)
        self.assertEqual(metrics["last_lesson_students"], 12)
        self.assertEqual(metrics["avg_minutka_pct"], 100)
        self.assertEqual(metrics["total_fines"], 500)
        self.assertEqual(metrics["total_fines_paid"], 300)

    def test_plain_and_blank_top_rows_keep_all_lessons(self):
        for banner in (None, ""):
            with self.subTest(banner=banner):
                with patch.object(loader, "_load_workbook", return_value=workbook_bytes(banner)):
                    lessons = loader.load_minutka.__wrapped__("fixture")
                self.assertEqual(lessons["Количество учеников в школе"].tolist(), [15, 14, 12, 12])


if __name__ == "__main__":
    unittest.main()

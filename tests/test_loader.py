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


class StreamFeedbackTest(unittest.TestCase):
    def test_renamed_school_combines_feedback_under_current_name(self):
        answers = pd.DataFrame({
            "По какой школе оставляешь обратную связь?":
                [" Школа умных денег ", "Школа умных действий"],
            "Насколько ты удовлетворен(а) пользой от контента на занятии в школе?": [8, 10],
            "Отметка времени": ["2026-10-22 17:59:42"] * 2,
        })
        with patch.object(loader, "_parse_sheet", return_value=answers):
            ratings = loader.load_school_ratings.__wrapped__(41)
            dates = loader.load_nps_answers.__wrapped__(41)
        self.assertEqual(ratings["Школа"].tolist(), ["Школа умных действий"])
        self.assertEqual(ratings["Рейтинг"].tolist(), [9])
        self.assertEqual(ratings["Отзывов"].tolist(), [2])
        self.assertEqual(dates["Школа"].tolist(), ["Школа умных действий"] * 2)

    def test_registry_and_scorecard_keep_renamed_school_connected(self):
        registry = pd.DataFrame({
            loader.COL_SCHOOL: ["Школа умных денег"],
            loader.COL_CLUSTER: ["Кластер"],
            loader.COL_URL: ["https://docs.google.com/spreadsheets/d/original-school/edit"],
        })
        with patch.object(loader, "_read_csv_utf8", return_value=registry):
            result = loader.load_registry.__wrapped__()
        self.assertEqual(result["Школа"].tolist(), ["Школа умных действий"])
        self.assertEqual(result["sheet_id"].tolist(), ["original-school"])
        self.assertEqual(loader._clean_school_name("Школа умных денег - 40 поток"),
                         "Школа умных действий")

    def test_control_report_uses_stream_feedback(self):
        empty = pd.DataFrame(columns=["Школа", "Дата"])
        with patch.object(loader, "load_nps_answers", return_value=empty) as read:
            report = loader.build_control_report.__wrapped__(41)
        read.assert_called_once_with(41)
        self.assertEqual(report["period"], (None, None))

    def test_stream_41_averages_valid_scores_and_counts_only_valid_responses(self):
        answers = pd.DataFrame({
            "По какой школе оставляешь обратную связь?": [" Школа А "] * 5 + ["Школа Б"],
            "Насколько ты удовлетворен(а) пользой от контента на занятии в школе?":
                ["10", "8,5", "нет", "11", "-1", "9"],
        })
        with patch.object(loader, "_parse_sheet", return_value=answers):
            result = loader.load_school_ratings.__wrapped__(41).set_index("Школа")
        self.assertEqual(result.loc["Школа А", "Рейтинг"], 9.25)
        self.assertEqual(result.loc["Школа А", "Отзывов"], 2)
        self.assertEqual(result.loc["Школа Б", "Рейтинг"], 9)

    def test_answer_source_depends_on_stream(self):
        answers = pd.DataFrame({
            "По какой школе оставляешь обратную связь?": ["Школа А"],
            "Отметка времени": ["2026-10-22 17:59:42"],
        })
        for stream, source in [(41, "1VrryWYEg2beIzHNDvIHlJ-9UYzoUsDBnrGfz1pmZpzI"),
                               (40, loader.NPS_SPREADSHEET_ID)]:
            with patch.object(loader, "_parse_sheet", return_value=answers) as read:
                result = loader.load_nps_answers.__wrapped__(stream)
                self.assertEqual(result["Школа"].tolist(), ["Школа А"])
                read.assert_called_once_with(source, loader.NPS_ANSWERS_SHEET)


class ScorecardStreamTest(unittest.TestCase):
    def test_stream_specific_scorecard_source_without_nps_column(self):
        data = pd.DataFrame({
            loader._SCORE_NAME_COL: ["Test school"],
            "criterion A": [True],
            "criterion B": [False],
            loader._SCORE_TOTAL: [None],
        })
        for stream, source in [(41, "1BsPFOq3crfulwetePM9HWz6W2jdR0qaLF0imeSELmVE"),
                               (40, loader.SCORECARD_ID),
                               (None, loader.SCORECARD_ID)]:
            with self.subTest(stream=stream):
                with patch.object(loader, "_parse_sheet", return_value=data) as read:
                    card = loader.load_scorecard.__wrapped__(stream=stream)
                read.assert_called_once_with(source, loader.SCORECARD_SHEET)
                self.assertEqual(card["criteria"], ["criterion A", "criterion B"])
                self.assertEqual(card["data"].iloc[0, 0], "Test school")
                self.assertEqual(card["data"].iloc[0, -1], 1)
                self.assertTrue(card["filled"])

    def test_previous_scorecard_stays_on_legacy_source(self):
        with patch.object(loader, "_parse_sheet", return_value=pd.DataFrame()) as read:
            loader.load_scorecard.__wrapped__(previous=True)
        read.assert_called_once_with(loader.SCORECARD_ID, loader.SCORECARD_PREV)


class SchoolHeadersTest(unittest.TestCase):
    def test_separate_stream_tabs_load_current_data_and_preserve_history(self):
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine="openpyxl") as writer:
            for name, stream, students in [("МИНУТКА_ДАРОВАНИЯ", 40, 42),
                                            ("41 МИНУТКА_ДАРОВАНИЯ", 41, 40)]:
                frame = pd.DataFrame({"Поток": [stream], "Дата": ["2026-10-24"], "Занятие": [1],
                                      "Количество учеников в школе": [students],
                                      "Количество сданных форм": [students],
                                      "Процент выполнения": [1]})
                if stream == 40:
                    duplicate = frame.copy()
                    duplicate["Поток"] = 41
                    duplicate["Количество учеников в школе"] = 99
                    frame = pd.concat([frame, duplicate], ignore_index=True)
                frame.to_excel(writer, sheet_name=name, index=False)
            for name, stream, amount in [("ШТРАФЫ", 40, 500), ("41 ШТРАФЫ", 41, 600)]:
                pd.DataFrame({"Поток": [stream], "Причина штрафа": ["Опоздание"],
                              "Сумма штрафа": [amount], "Сумма погашения": [0]}).to_excel(
                                  writer, sheet_name=name, index=False)
        with patch.object(loader, "_load_workbook", return_value=output.getvalue()):
            minutka = loader.load_minutka.__wrapped__("fixture")
            fines = loader.load_fines.__wrapped__("fixture")
            lessons = loader.load_lessons.__wrapped__("fixture")
        self.assertEqual(set(minutka["Поток"]), {40, 41})
        self.assertEqual(len(minutka), 2)
        self.assertEqual(set(lessons["Поток"]), {40, 41})
        self.assertEqual(loader.school_metrics(minutka, fines, 41)["first_lesson_students"], 40)
        self.assertEqual(loader.school_metrics(minutka, fines, 41)["total_fines"], 600)
        self.assertEqual(loader.school_metrics(minutka, fines, 40)["total_fines"], 500)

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

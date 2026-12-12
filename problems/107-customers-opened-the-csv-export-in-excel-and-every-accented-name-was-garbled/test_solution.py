import unittest

from solution import (FORMAT_MACHINE, UTF8_BOM, excel_opens_csv, fixed_export, fixed_import,
                      garbled_names, naive_export, naive_import, sample_orders)


def one_order(name: str, total: str = "₹100") -> list[dict[str, str]]:
    """A single-row export with the given customer name."""
    return [{"order_id": "1", "customer_name": name, "city": "Pune", "total": total}]


class ReproduceProblem(unittest.TestCase):
    def test_excel_garbles_accented_names_in_the_original_export(self):
        orders = sample_orders()
        garbled = garbled_names(orders, excel_opens_csv(naive_export(orders)))
        self.assertEqual(len(garbled), 4)
        self.assertIn("JosÃ© Ã�lvarez", garbled)

    def test_excel_garbles_the_rupee_sign_in_every_total(self):
        opened = excel_opens_csv(naive_export(one_order("Priya", "₹1,250")))
        self.assertEqual(opened[1][3], "â‚¹1,250")

    def test_plain_ascii_names_survive_which_is_why_nobody_noticed_in_testing(self):
        orders = one_order("Priya Sharma", "100")
        self.assertEqual(garbled_names(orders, excel_opens_csv(naive_export(orders))), [])


class FixExcelExport(unittest.TestCase):
    def test_excel_shows_every_name_exactly_as_exported(self):
        orders = sample_orders()
        self.assertEqual(garbled_names(orders, excel_opens_csv(fixed_export(orders))), [])

    def test_excel_export_starts_with_a_utf8_bom(self):
        self.assertTrue(fixed_export(one_order("Zoë")).startswith(UTF8_BOM))

    def test_bom_does_not_appear_in_the_first_header_inside_excel(self):
        opened = excel_opens_csv(fixed_export(one_order("Zoë")))
        self.assertEqual(opened[0][0], "order_id")

    def test_commas_and_quotes_in_names_stay_in_one_cell(self):
        name = 'Müller, "Zoë"'
        opened = excel_opens_csv(fixed_export(one_order(name)))
        self.assertEqual(opened[1][1], name)

    def test_empty_export_has_only_the_header_row(self):
        opened = excel_opens_csv(fixed_export([]))
        self.assertEqual(opened, [["order_id", "customer_name", "city", "total"]])

    def test_unknown_format_is_rejected(self):
        with self.assertRaises(ValueError):
            fixed_export(one_order("Zoë"), export_format="xlsx")


class FixMachineClientsAndImport(unittest.TestCase):
    def test_machine_export_has_no_bom(self):
        data = fixed_export(one_order("Zoë"), export_format=FORMAT_MACHINE)
        self.assertFalse(data.startswith(UTF8_BOM))

    def test_bom_breaks_a_naive_importer_first_column(self):
        rows = naive_import(fixed_export(one_order("Zoë")))
        self.assertNotIn("order_id", rows[0])

    def test_fixed_importer_reads_files_with_a_bom(self):
        rows = fixed_import(fixed_export(sample_orders()))
        self.assertEqual(rows, sample_orders())

    def test_fixed_importer_reads_files_without_a_bom(self):
        data = fixed_export(sample_orders(), export_format=FORMAT_MACHINE)
        self.assertEqual(fixed_import(data), sample_orders())


if __name__ == "__main__":
    unittest.main()

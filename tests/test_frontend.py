import re
import unittest
from html.parser import HTMLParser
from pathlib import Path


VOID_ELEMENTS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}


class FrontendParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()
        self.classes = set()
        self.parents = {}
        self.tags = []
        self.stack = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        element_id = attributes.get("id")
        self.tags.append(tag)
        if element_id:
            self.assert_unique_id(element_id)
            self.ids.add(element_id)
            self.parents[element_id] = [
                parent_id for _, parent_id in self.stack if parent_id
            ]
        for class_name in attributes.get("class", "").split():
            self.classes.add(class_name)
        if tag not in VOID_ELEMENTS:
            self.stack.append((tag, element_id))

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index][0] == tag:
                del self.stack[index:]
                break

    def assert_unique_id(self, element_id):
        if element_id in self.ids:
            raise AssertionError(f"Doppelte HTML-ID: {element_id}")


class FrontendTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        static = Path(__file__).parents[1] / "smartshopping" / "static"
        cls.html = (static / "index.html").read_text()
        cls.javascript = (static / "app.js").read_text()
        cls.css = (static / "styles.css").read_text()
        cls.compose = (Path(__file__).parents[1] / "docker-compose.yml").read_text()
        cls.parser = FrontendParser()
        cls.parser.feed(cls.html)

    def test_settings_contains_store_management(self):
        self.assertIn("settings-modal", self.parser.ids)
        self.assertIn("settings-button", self.parser.ids)
        self.assertIn("settings-modal", self.parser.parents["store-form"])
        self.assertEqual(self.parser.parents["store-form"], ["settings-modal"])
        self.assertIn("list-panel", self.parser.classes)
        self.assertNotIn("store-panel", self.parser.classes)
        self.assertNotIn("add-panel", self.parser.classes)
        self.assertNotIn("items-panel", self.parser.classes)

    def test_article_and_quantity_share_one_responsive_row(self):
        self.assertIn("add-form", self.parser.parents["item-name"])
        self.assertIn("add-form", self.parser.parents["item-quantity"])
        self.assertIn("grid-template-columns: minmax(0, 1fr) 140px auto", self.css)
        self.assertIn("grid-template-columns: minmax(0, 1fr) 92px 42px", self.css)

    def test_suggestions_add_directly_and_clear_the_form(self):
        self.assertIn("suggestion-list", self.parser.ids)
        self.assertNotIn("datalist", self.parser.tags)
        self.assertIn("option.addEventListener(\"click\"", self.javascript)
        self.assertIn("void addItem(item.name, elements.itemQuantity.value)", self.javascript)
        self.assertIn("elements.addForm.reset()", self.javascript)
        self.assertIn("hideSuggestions()", self.javascript)
        self.assertIn("event.key === \"Enter\"", self.javascript)

    def test_frontend_files_are_versioned(self):
        self.assertIn("/static/app.js?v=0.3.2", self.html)
        self.assertIn("/static/styles.css?v=0.3.2", self.html)
        self.assertIn("SmartShopping 0.3.2", self.html)

    def test_docker_image_is_versioned_for_rebuilds(self):
        self.assertIn("image: smartshopping:0.3.2", self.compose)
        self.assertIn("pull_policy: build", self.compose)

    def test_position_numbers_are_not_displayed(self):
        self.assertNotIn("position-badge", self.html)
        self.assertNotIn("position-badge", self.javascript)
        self.assertNotIn("position-badge", self.css)
        self.assertNotIn("item.position", self.javascript)

    def test_mobile_list_selector_is_available(self):
        self.assertIn("mobile-list-select", self.parser.ids)
        self.assertIn("elements.mobileListSelect.replaceChildren", self.javascript)
        self.assertIn("elements.mobileListSelect.addEventListener(\"change\"", self.javascript)
        self.assertIn(".mobile-list-picker", self.css)
        self.assertIn("grid-template-columns: auto minmax(0, 1fr)", self.css)

    def test_mobile_fields_use_ios_zoom_safe_font_size(self):
        mobile_css = self.css.split("@media (max-width: 760px)", 1)[1]
        self.assertGreaterEqual(mobile_css.count("font-size: 16px"), 2)
        self.assertNotIn("padding: 7px 9px;\n    font-size: 14px", mobile_css)
        self.assertNotIn("maximum-scale", self.html)
        self.assertNotIn("user-scalable", self.html)

    def test_last_purchased_info_opens_on_long_press(self):
        self.assertIn("item-info-popup", self.parser.ids)
        self.assertIn("row.dataset.lastPurchasedAt = item.last_purchased_at", self.javascript)
        self.assertIn("function formatPurchaseDate", self.javascript)
        self.assertIn("timeZone: \"Europe/Berlin\"", self.javascript)
        self.assertIn("function startItemInfoPress", self.javascript)
        self.assertIn("}, 550);", self.javascript)
        self.assertIn("Zuletzt gekauft: ${lastPurchased}", self.javascript)
        self.assertNotIn("item-last-purchased", self.javascript)
        self.assertNotIn("item-last-purchased", self.css)

    def test_long_press_popup_closes_on_release(self):
        self.assertIn("function cancelItemInfoPress", self.javascript)
        self.assertIn("document.addEventListener(\"pointerup\", cancelItemInfoPress)", self.javascript)
        self.assertIn("document.addEventListener(\"pointercancel\", cancelItemInfoPress)", self.javascript)
        self.assertIn("copy.addEventListener(\"pointerleave\", cancelItemInfoPress)", self.javascript)
        self.assertIn("elements.itemInfoPopup.hidden = true", self.javascript)
        self.assertIn("pointer-events: none", self.css)

    def test_all_javascript_id_selectors_exist(self):
        selectors = set(re.findall(r'querySelector\("#([^"]+)"\)', self.javascript))
        self.assertEqual(selectors - self.parser.ids, set())
        self.assertIn("autocomplete", self.parser.classes)


if __name__ == "__main__":
    unittest.main()

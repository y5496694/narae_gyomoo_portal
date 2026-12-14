"""Offline checks for the portable K-에듀파인 guide."""
from html.parser import HTMLParser
from pathlib import Path
import runpy
import unittest

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / 'skills' / 'narae-gyomu-edufine'
guide = runpy.run_path(str(SKILL/'scripts'/'build_guide.py'))


class GuidePage(HTMLParser):
    def __init__(self):
        super().__init__()
        self.targets, self.links, self.topics, self.filters = [], [], set(), set()

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'article':
            self.targets.append('#'+a['id'])
            self.topics.add(a['data-area'])
        if tag == 'a':
            self.links.append(a['href'])
        if tag == 'button' and 'data-area' in a:
            self.filters.add(a['data-area'])
        if 'src' in a or tag in ('iframe','form'):
            raise AssertionError('Guide must be standalone')


class GuideTests(unittest.TestCase):
    def test_all_topics_are_linked_and_filterable(self):
        doc = guide['build']()
        self.assertNotIn('@@', doc)
        p = GuidePage()
        p.feed(doc)
        self.assertEqual([a for a in p.links if a != '#home'], p.targets)
        # Every article has a back link, and the fixed toolbar has one more.
        self.assertEqual(p.links.count('#home'),len(p.targets)+1)
        self.assertEqual(len(set(p.targets)), 20)
        self.assertLessEqual(p.topics - {'start'},p.filters)

    def test_disambiguates_transitions_and_read_only_operations(self):
        doc = guide['build']()
        for text in ('교데통', '조회만 가능', '2026년 12월 31일', '문서등록대장(다년도검색)',
                     '원인행위금액', '행정처리번호', '예산 과목과 구입 방법은 뺍니다',
                     '반송되었습니다', '공람완료', '검사검수요청목록', '지식맵'):
            self.assertIn(text, doc)
        self.assertNotIn('~~~', doc)
        self.assertNotIn('**', doc)

    def test_invalid_tables_fail_and_raw_html_is_escaped(self):
        with self.assertRaises(ValueError):
            guide['content'](['| A | B |','| --- | --- |','| one |'])
        self.assertIn('&lt;script&gt;', guide['content'](['<script>']))

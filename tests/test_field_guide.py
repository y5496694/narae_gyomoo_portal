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
        self.assertNotIn('공람완료 상세 절차는 이번 탐색', doc)
        self.assertIn('실제 목록 조회와 공람일시·처리유형', doc)

    def check_book(self, doc, count):
        p = GuidePage()
        p.feed(doc)
        self.assertEqual(len(set(p.targets)), count)
        self.assertEqual([a for a in p.links if a.startswith('#p')], p.targets)
        self.assertEqual(p.links.count('#home'), count+1)
        self.assertLessEqual(p.topics, p.filters)
        for token in ('@@', '**', '~~~', '](https://'):
            self.assertNotIn(token, doc)
        return p

    def test_supplement_covers_both_systems(self):
        doc = guide['build'](supplement=True)
        p = self.check_book(doc, 17)
        self.assertEqual(p.topics, {'edmgr', 'neis', 'duty', 'special', 'help'})
        for name in ('기관접수대기', '강제종료·공람', '제출진행상태', '전송일시',
                     '에듀파인연계결재진행상태조회', '육아시간실적조회', '통계항목별 진행현황 조회'):
            self.assertIn(name, doc)

    def test_iep_is_standalone_with_no_saved_pupil_data(self):
        doc = guide['build'](iep=True)
        p = self.check_book(doc, 15)
        self.assertEqual(p.topics, {'prep', 'plan', 'evaluate', 'transfer', 'review'})
        self.assertEqual(doc.count('type="checkbox"'), 12)
        for source in ('prize.cbe.go.kr', 'www.goe.go.kr', 'www.law.go.kr'):
            self.assertTrue(any(url.startswith('https://'+source+'/') for url in p.links))
        for term in ('localStorage', 'sessionStorage', 'fetch(', 'document.cookie'):
            self.assertNotIn(term, doc)
        for period in ('학기별', '월별'):
            for role in ('교과담당','담임'):
                self.assertIn(period+'개별화교육계획/평가조회('+role+')', doc)
        for term in ('전입생개별화교육추가조회및승인', '마감이후수정이력조회', '전송현황', '수강학생편성'):
            self.assertIn(term, doc)
        self.assertNotIn('<a ', guide['inline']('[link](https://www.goe.go.kr.invalid/a)'))

    def test_invalid_tables_fail_and_raw_html_is_escaped(self):
        with self.assertRaises(ValueError):
            guide['content'](['| A | B |','| --- | --- |','| one |'])
        self.assertIn('&lt;script&gt;', guide['content'](['<script>']))

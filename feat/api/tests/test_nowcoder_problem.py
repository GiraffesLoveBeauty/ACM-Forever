import hashlib
import unittest

from feat.api.acm_api.nowcoder_problem import parse_catalog_page, parse_problem_page, problem_id, problem_url


def catalog(rows):
    return f"""
        <div class="js-problem-list"><table><tbody>
          <tr><th>题号</th><th>标题</th><th>显示知识点</th><th>难度</th><th>通过人数</th></tr>
          {rows}
        </tbody></table></div>
    """


CATALOG_ROW = """
    <tr data-problemid="330166">
      <td><a href="/acm/problem/330166">NC330166</a></td>
      <td class="fn-right" colspan="2">
        <a class="title" href="/acm/problem/330166">路径计数</a>
        <a class="tag-label js-tag" data-id="1263">广度优先搜索(BFS)</a>
        <a class="tag-label js-tag" data-id="1289">字符串</a>
        <a class="tag-label js-tag" data-id="1289">字符串</a>
      </td>
      <td>1800</td><td>99</td>
    </tr>
"""
DESCRIPTION = r"""
    <div class="subject-question">
      <p>求 <img src="https://www.nowcoder.com/equation?tex=x" alt="x"> 的值。</p>
      <pre><code>  name = "sample"
    print(name)</code></pre>
      <img src="https://uploadfiles.nowcoder.com/images/example.png" alt="示意图">
      <script>alert('foreign script')</script>
    </div>
    <h2>输入描述:</h2>
    <pre>第一行给出 <img src="https://hr.nowcoder.com/equation?tex=n" alt="n">\r
第二行给出数据。</pre>
    <h2>输出描述:</h2>
    <pre>输出结果。</pre>
""".replace(r"\r", "\r")


def problem(body, pid="330166"):
    return f"""
        <html><head><title>页面标题</title></head><body>
        <div class="question-title">测试题名</div>
        <div class="terminal-topic">
          <div class="question-intr">
            <span>题号：NC{pid}</span><br>
            <span>时间限制：C/C++ 1秒，其他语言2秒</span><br>
            <span>空间限制：C/C++ 256 M，其他语言512 M</span><br>
            <span>Special Judge, 64bit IO Format: %lld</span>
          </div>
          <div class="subject-describe">{body}</div>
        </div>
        </body></html>
    """


SAMPLE = """
    <div class="question-oi">
      <div class="question-oi-hd">示例1</div>
      <div class="question-oi-bd">
        <div class="question-oi-mod">
          <h2>输入</h2><textarea>复制按钮附带的值</textarea>
          <div class="question-oi-cont"><pre>2\r\n  &lt;3&gt;  \r\n</pre></div>
        </div>
        <div class="question-oi-mod"><h2>输出</h2>
          <div class="question-oi-cont"><pre>5\r\n</pre></div>
        </div>
        <div class="question-oi-mod"><h2>说明</h2>
          <div class="question-oi-cont"><pre>结果是 <img src="https://www.nowcoder.com/equation?tex=5" alt="5">。</pre></div>
        </div>
      </div>
    </div>
"""


class NowcoderProblemTests(unittest.TestCase):
    def test_accepts_nc_and_numeric_ids(self):
        self.assertEqual(problem_id(" Nc330166 "), "330166")
        self.assertEqual(problem_url("330166"), "https://ac.nowcoder.com/acm/problem/330166")
        for raw in ("NC0", "001", "NC１", "../1", "NC1234567890", 123):
            with self.subTest(raw=raw), self.assertRaisesRegex(ValueError, "牛客题号"):
                problem_id(raw)

    def test_catalog_extracts_native_tags_and_difficulty(self):
        item, = parse_catalog_page(catalog(CATALOG_ROW))
        self.assertEqual(item["problem_id"], "330166")
        self.assertEqual(item["contest_id"], "")
        self.assertEqual(item["problem_name"], "路径计数")
        self.assertEqual(item["problem_rating"], 1800)
        self.assertEqual(item["tags"], ["广度优先搜索(BFS)", "字符串"])
        self.assertEqual(item["nowcoder"]["native_tags"], [
            {"id": "1263", "name": "广度优先搜索(BFS)"},
            {"id": "1289", "name": "字符串"},
        ])
        unscored, = parse_catalog_page(catalog(CATALOG_ROW.replace(">1800<", ">--<")))
        self.assertIsNone(unscored["problem_rating"])

    def test_catalog_only_accepts_explicit_no_matches(self):
        no_matches = """
          <tr><td>本题单暂未收录题目，<a href="/acm/problem/list">点击此处</a>查看题库全部题目</td></tr>
        """
        self.assertEqual(parse_catalog_page(catalog(no_matches)), [])
        for raw in (catalog(""), "<title>登录</title>"):
            with self.subTest(raw=raw), self.assertRaisesRegex(ValueError, "目录"):
                parse_catalog_page(raw)
        broken = catalog(CATALOG_ROW.replace('class="title" href="/acm/problem/330166"',
                                             'class="title" href="/acm/problem/300000"'))
        with self.assertRaisesRegex(ValueError, "链接不匹配"):
            parse_catalog_page(broken)

    def test_problem_preserves_limits_formulas_and_multiline_samples(self):
        raw = problem(DESCRIPTION + SAMPLE).encode("utf-8")
        item, body = parse_problem_page(raw, "NC330166")
        self.assertEqual(item["problem_name"], "测试题名")
        self.assertEqual(item["nowcoder"]["limits"], {
            "time": "C/C++ 1秒，其他语言2秒",
            "memory": "C/C++ 256 M，其他语言512 M",
            "special_judge": True,
        })
        self.assertNotIn("tags", item)
        self.assertNotIn("problem_rating", item)
        self.assertEqual(body["statement_language"], "zh-CN")
        self.assertEqual(body["sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(body["samples"], [
            {"index": 1, "input": "2\n  <3>  \n", "output": "5\n", "explanation": r"结果是 \(5\)。"},
        ])
        markup = body["statement_html"]
        self.assertIn(r"求 \(x\) 的值", markup)
        self.assertIn(r"第一行给出 \(n\)<br>第二行给出数据", markup)
        self.assertIn('<pre><code>  name = "sample"\n    print(name)</code></pre>', markup)
        self.assertIn("时间限制：C/C++ 1秒，其他语言2秒", markup)
        self.assertIn("样例 1 说明", markup)
        self.assertIn("https://uploadfiles.nowcoder.com/images/example.png", markup)
        self.assertNotIn("复制按钮附带的值", markup)
        self.assertNotIn("foreign script", markup)

    def test_function_samples_use_return_value_as_output(self):
        example = SAMPLE.replace("<h2>输出</h2>", "<h2>返回值</h2>")
        _, body = parse_problem_page(problem(DESCRIPTION + example + example.replace("示例1", "示例2")), "330166")
        self.assertEqual([s["output"] for s in body["samples"]], ["5\n", "5\n"])
        self.assertEqual(body["samples"][1]["input"], "2\n  <3>  \n")
        self.assertIn("结果是", body["samples"][0]["explanation"])
        duplicate = example.replace("<h2>说明</h2>", "<h2>输出</h2>")
        with self.assertRaisesRegex(ValueError, "样例 1"):
            parse_problem_page(problem(DESCRIPTION + duplicate), "330166")

    def test_empty_description_requires_both_io_sections_and_a_complete_example(self):
        blank = '<div class="subject-question"><br /></div>'
        inputs = '<h2>输入描述:</h2><pre><div>第一行是组数。</div></pre>'
        outputs = '<h2>输出描述：</h2><pre>输出各组的答案。</pre>'
        _, body = parse_problem_page(problem(blank + inputs + outputs + SAMPLE), "330166")
        self.assertIn("原站未提供题目描述", body["statement_html"])
        self.assertIn("第一行是组数。", body["statement_text"])
        self.assertIn("输出各组的答案。", body["statement_text"])
        self.assertEqual(body["samples"][0]["output"], "5\n")
        for partial in [
            SAMPLE, inputs + SAMPLE, outputs + SAMPLE, inputs + outputs,
            inputs + outputs.replace("输出各组的答案。", "<br>") + SAMPLE,
            inputs + outputs + SAMPLE.replace("5\r\n", " "),
        ]:
            with self.subTest(partial=partial), self.assertRaisesRegex(ValueError, "正文为空"):
                parse_problem_page(problem(blank + partial), "330166")

    def test_empty_description_accepts_only_recoverable_equations_as_io_content(self):
        inputs = '<img src="https://hr.nowcoder.com/equation?tex=0%3Cn" alt="">'
        outputs = '<img src="https://www.nowcoder.com/equation" alt="n+1">'
        raw = problem(
            '<div class="subject-question"><br></div>'
            f'<h2>输入描述:</h2><pre><div>{inputs}</div></pre>'
            f'<h2>输出描述:</h2><pre><span>{outputs}</span></pre>' + SAMPLE
        )
        _, body = parse_problem_page(raw, "330166")
        self.assertIn(r"\(0<n\)", body["statement_text"])
        self.assertIn(r"\(n+1\)", body["statement_html"])
        self.assertEqual(body["samples"][0]["output"], "5\n")
        for broken in [
            raw.replace(inputs, '<img src="https://hr.nowcoder.com/equation?tex=%20">'),
            raw.replace(outputs, outputs.replace("www.nowcoder.com", "www.nowcoder.com.example")),
        ]:
            with self.subTest(broken=broken), self.assertRaisesRegex(ValueError, "正文为空"):
                parse_problem_page(broken, "330166")

    def test_equations_without_alt_use_trusted_encoded_tex(self):
        raw = problem(r'''<div class="subject-question">
            <img src="https://www.nowcoder.com/equation?tex=10%5E9%2B7">
            <img src="https://www.nowcoder.com/equation?tex=a+b">
            <img src="https://hr.nowcoder.com/equation?tex=1%20%5Cle%20n%20%5C" alt="">
            <img src="https://ac.nowcoder.com/equation?tex=0%3Cn" alt=" ">
            <img src="https://www.nowcoder.com/equation?tex=unwanted" alt="preferred \">
            <img src="https://www.nowcoder.com.example/equation?tex=foreign">
            <img src="https://www.nowcoder.com/other?tex=wrongpath">
        </div>''')
        _, body = parse_problem_page(raw, "330166")
        for formula in (r"\(10^9+7\)", r"\(a+b\)", r"\(1 \le n\)", r"\(0<n\)", r"\(preferred\)"):
            self.assertIn(formula, body["statement_text"])
        self.assertIn(r"\(0&lt;n\)", body["statement_html"])
        for value in ("unwanted", "foreign", "wrongpath"):
            self.assertNotIn(value, body["statement_text"])

    def test_untrusted_equation_images_are_not_interpreted(self):
        description = DESCRIPTION.replace(
            "https://www.nowcoder.com/equation?tex=x", "https://www.nowcoder.com.example/equation?tex=x",
        )
        _, body = parse_problem_page(problem(description), "330166")
        self.assertNotIn(r"\(x\)", body["statement_html"])
        self.assertIn('alt="x"', body["statement_html"])

    def test_malformed_or_mismatched_problems_fail(self):
        with self.assertRaisesRegex(ValueError, "题号"):
            parse_problem_page(problem(DESCRIPTION, pid="330167"), "330166")
        with self.assertRaisesRegex(ValueError, "正文为空"):
            parse_problem_page(problem('<div class="subject-question"> </div>'), "330166")
        with self.assertRaisesRegex(ValueError, "样例 1"):
            parse_problem_page(problem(DESCRIPTION + SAMPLE.replace("输出</h2>", "其他</h2>")), "330166")
        with self.assertRaisesRegex(ValueError, "编号"):
            parse_problem_page(problem(DESCRIPTION + SAMPLE + SAMPLE), "330166")
        _, body = parse_problem_page(problem(DESCRIPTION), "330166")
        self.assertEqual(body["samples"], [])

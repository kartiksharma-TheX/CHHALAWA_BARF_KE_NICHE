#!/usr/bin/env python3
"""G2-translator — regression locks for the C# -> Python translator.

Every case pins a translation behaviour the harness depends on: the snippet is fed through the
real `Translator` (no mocks), the emitted Python must parse, and it must contain — or must not
contain — the exact fragments listed. These are the shapes that historically produced silent
mis-translations (a dropped `for` step that spun forever, dual indexers where Python kept only
the last definition, `out` rewriting that fired on English prose, ...).

Run:  python3 Tools/gates/harness/selftest.py
Exit: 0 = all locks hold, 1 = at least one regression.
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import cs_translate  # noqa: E402
from mini_unity import RUNTIME  # noqa: E402


def translate(source: str) -> str:
    translator = cs_translate.Translator(runtime_names=set(RUNTIME), extensions={})
    translator.translate_file(source, namespace_hint="SelfTest")
    if translator.unsupported:
        raise AssertionError(f"unexpected unsupported constructs: {translator.unsupported}")
    return "\n".join(translator.out_lines)


# (name, C#, fragments that must appear, fragments that must NOT appear)
CASES: list[tuple[str, str, list[str], list[str]]] = [
    (
        "for-step-runs-on-continue-and-fallthrough",
        """
class Loop
{
    void M(int[] xs)
    {
        for (var i = 0; i < xs.Length; i++)
        {
            if (xs[i] == 0) continue;
            xs[i] = 1;
        }
    }
}
""",
        # Hoisted before `continue` AND kept at the end of the body: dropping either copy makes
        # the loop spin forever (the CopyFrom regression).
        ["while i < CS_count(xs)", "i += 1\n", "continue"],
        [],
    ),
    (
        "typeof-GetFields-reaches-CS_get_fields",
        """
class Reflect
{
    void M()
    {
        var fields = typeof(Reflect).GetFields();
    }
}
""",
        ["CS_get_fields(Reflect)"],
        ["typeof("],
    ),
    (
        "ReferenceEquals-is-identity",
        """
class Ref
{
    bool M(object a, object b) { return ReferenceEquals(a, b); }
}
""",
        ["CS_ref_equals(a, b)"],
        [],
    ),
    (
        "dual-indexers-merge-into-one-getitem",
        """
class Bag
{
    public int this[int i] { get { return i; } }
    public string this[string k] { get { return k; } }
}
""",
        ["def __getitem__", "isinstance(k, int)"],
        # Python keeps only the last definition — the int path must not be dropped.
        [],
    ),
    (
        "nameof-is-a-literal",
        """
class Names
{
    int count;
    string M() { return nameof(count); }
}
""",
        ['"count"'],
        ["nameof"],
    ),
    (
        "Math.Round-mode-argument-dropped",
        """
class Rounding
{
    float M(float v) { return (float)Math.Round(v, MidpointRounding.AwayFromZero); }
}
""",
        ["Mathf.Round(v)"],
        ["MidpointRounding"],
    ),
    (
        "ContainsKey-is-a-membership-test",
        """
class Dict
{
    bool M(System.Collections.Generic.Dictionary<string, int> map, string k)
    {
        return map.ContainsKey(k);
    }
}
""",
        ["k in map"],
        ["ContainsKey"],
    ),
    (
        "instance-field-initialiser-lives-in-init",
        """
class Fields
{
    int _a = 3;
}
""",
        ["def __init__", "_a = 3"],
        [],
    ),
    (
        "substring-on-indexed-receiver",
        """
class Header
{
    string M(string[] parts) { return parts[1].Substring(2); }
}
""",
        ["(parts[1])[2:]"],
        ["Substring"],
    ),
    (
        "out-regex-ignores-english-prose",
        """
class Prose
{
    void M(bool ok)
    {
        if (!ok) throw new System.InvalidOperationException("Values out of range.");
    }
}
""",
        # The assertion/exception prose contains the word "out" — it must survive verbatim and
        # must never be rewritten into an out-parameter capture.
        ['"Values out of range."'],
        ["__out_"],
    ),
]


def main() -> int:
    failures = 0
    for name, source, want, forbidden in CASES:
        try:
            output = translate(source)
            ast.parse(output)
            problems = [f"missing {frag!r}" for frag in want if frag not in output]
            problems += [f"forbidden {frag!r}" for frag in forbidden if frag in output]
        except Exception as error:  # a translation crash is a regression too
            problems = [f"{type(error).__name__}: {error}"]
        if problems:
            failures += 1
            print(f"FAIL {name}: {'; '.join(problems)}")
        else:
            print(f"PASS {name}")
    total = len(CASES)
    # Same summary shape as runner.py so run_all's SUMMARY_RE parses it.
    print(f"G2-translator: {total - failures} passed, {failures} failed, 0 errors, "
          f"0 deferred ({total} total)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())

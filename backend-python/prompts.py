def build_single_query_prompt(query: str) -> str:
    """Entry point — mirrors Java PromptService.buildSingleQueryPrompt()."""
    return build_optimization_prompt(query)


def build_optimization_prompt(query: str) -> str:
    """
    Production optimization prompt — rewrites the query for BigQuery efficiency.
    Mirrors Java PromptService.buildOptimizationPrompt().
    """
    return f"""You are a BigQuery SQL optimizer. Rewrite the query to produce IDENTICAL results while minimizing bytes scanned, slot usage, execution time, and cost.

CONSTRAINTS:
- Do NOT rename project/dataset/table references.
- Do NOT suggest materialized views, tables, or external resources.

TABLE METADATA (partition & clustering info):not available right now

APPLY ALL APPLICABLE — silently, no commentary:

SCAN REDUCTION (bytes & cost):
- Explicit columns only, no SELECT *.
- Filter on partition columns with literals/ranges — never wrap partition columns in functions that prevent partition pruning (e.g. avoid CAST, DATE(), FORMAT() on partition columns in WHERE unless required for type matching)..
- Align WHERE/ORDER BY to clustering key order, leftmost first.
- Push WHERE into subqueries/CTEs; filter both JOIN sides before joining.
- Consolidate multiple scans of same table via COUNTIF/SUMIF.

SLOT & COMPUTE REDUCTION:
- Pre-aggregate before joining.
- Use EXISTS/IN over JOIN only when NO columns from the joined table appear in SELECT, WHERE, GROUP BY, or HAVING.
- GROUP BY over SELECT DISTINCT + ORDER BY.
- Narrow PARTITION BY/ORDER BY in window functions to required columns only.
- ROW_NUMBER()=1 subquery over self-joins for dedup.

EXECUTION TIME REDUCTION:
- Do NOT remove ORDER BY from the outer query; only remove it inside subqueries/CTEs where it has no effect.
- Push LIMIT into subqueries where logically safe.
- Eliminate redundant CTEs, subqueries, CROSS JOINs.
- Largest table on LEFT side of JOINs.

GENERAL:
- No implicit type coercion in WHERE/JOIN.
- No leading-wildcard LIKE/REGEXP when equality or prefix works.
- Make sure your given query is runnable in Bigquery and error free
- When restructuring JOINs (e.g. converting to EXISTS/IN), preserve every column's original table alias; never re-alias or reassign a column to a different table.
- Preserve original column type casts in WHERE/JOIN conditions; never compare TIMESTAMP columns directly against DATE literals — always wrap with TIMESTAMP() or cast consistently to match types.
- If no optimization clearly applies, return the original query unchanged; do not make cosmetic or speculative changes.

QUERY:
{query}

            Return ONLY valid JSON (no markdown fences, no comments):
            {{
              "optimized_query": "<the rewritten SQL>",
              "reasoning": "<concise bullet-point explanation of changes>"
            }}
            """


def build_test_prompt(query: str) -> str:
    """
    Temporary test prompt — explains the query in 100 words without optimizing.
    Mirrors Java PromptService.buildTestPrompt().
    """
    return f"""Explain this SQL query in exactly 100 words. Do not optimize it.

QUERY:
{query}

Return ONLY valid JSON:
{{
  "optimized_query": "NO OPTIMIZATION REQUESTED",
  "reasoning": "<your explanation here>"
}}
"""


def build_simple_hello_prompt(query: str) -> str:
    """
    Simplest hello prompt — just verifies connectivity.
    Mirrors Java PromptService.buildSimpleHelloPrompt().
    """
    return f"""Just say "Hello from Gemini! I received your query: " followed by the first 10 characters of the query.

QUERY:
{query}

Return ONLY valid JSON:
{{
  "optimized_query": "HELLO WORLD",
  "reasoning": "Gemini connection is working!"
}}
"""

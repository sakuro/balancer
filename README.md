# Balancer book

A fork of [raynquist/balancer](https://github.com/raynquist/balancer), a Factorio belt balancer blueprint book (Fall 2025).

## Blueprint books

Generated from `blueprints/balancer_book.txt`, one per belt tier. Each is a JSON file of the book.

| File | Belts |
|---|---|
| `blueprints/balancer_book.basic.json` | transport belt |
| `blueprints/balancer_book.fast.json` | fast transport belt |
| `blueprints/balancer_book.express.json` | express transport belt |
| `blueprints/balancer_book.turbo.json` | turbo transport belt |

## Changes from the original

- Removed the `other balancers`, `downgrades` and `FAQ` books.
- Removed the outermost row or column of belts from each blueprint when it holds only belts that flow into the balancer: the bottom row (north-facing), the top row (north-facing) and the right column (east-facing).
- Blocked the unconnected output of splitters that have no output filter: the empty side gets an output priority and a `no-item` filter. Splitters that used a `deconstruction-planner` filter now use `no-item`.
- Split the book into the four belt tiers above. Belts, underground belts and splitters are renamed to the tier, and the root book is titled `[item=<tier>splitter] Balancer book`.
- Dropped blueprints whose underground belt pairs span more tiles than the tier allows: a gap of 5 or more for basic, 7 or more for fast and 9 or more for express. Turbo drops none.

## Regenerating

`mise run rewrite` decodes the original book with `factorix` and runs `scripts/rewrite_balancer_book.py`.

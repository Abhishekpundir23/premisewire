# Checking the installed package with two workers

The [verification workflow](../.github/workflows/test.yml) has a
15-minute limit per Python version. The longest job in the
[previous run](https://github.com/Abhishekpundir23/premisewire/actions/runs/53152039168)
took 14 minutes 50 seconds. To leave more time for the same checks,
each job now runs the Python tests in two processes. The four Python
versions, Node.js tests and installed package checks stay in place.

## Run locally

From the checkout, with Node.js 22+ available and the wheel installed
in a clean Python environment, run `python -m tools.parallel_tests`.
Leave `PYTHONPATH` unset for installed package testing. To run serially,
use `python -m unittest discover -s tests -v`. The serial runner is also
useful on machines with limited memory.

The [runner](../tools/parallel_tests.py) assigns whole modules alternately
in sorted module order. Tests sharing a module keep their fixture and
discovery order. Workers share the checkout but have separate temporary
directories. Keep writable test data in temporary storage. The parent
streams complete lines as they arrive. Output from the two workers can
interleave.

The parent and both workers discover the full suite independently.
Each worker must report the same ordered assignments and every success
in its own group. A missing result, duplicate ID, import failure, skip,
custom suite, unexpected test or changed discovery fails the command.
The checks expect ordinary passing tests. If the suite starts using expected
failures or deliberate skips, revisit this rule explicitly.

## Same tests, different execution order

We held the [0.91.0 checkout](https://github.com/Abhishekpundir23/premisewire/commit/4a739cc2a957e8972de3298dc28b415ff0c945c8)
and installed wheel fixed. Only the parallel runs added the runner.
We measured these times before adding live logs and a check for custom
suites. Both versions assign the same modules to the same workers.

Each run used a fresh Linux ARM64 container with two logical CPUs,
1 GiB of memory, no swap or network, Python 3.12.15 and Node.js 22.23.2.
Wall time includes interpreter startup, discovery and logging. The peak
covers the container including file cache.

| Run | Seconds | Peak MiB | Distinct passes |
| --- | ---: | ---: | ---: |
| Serial | 284.503 | 414.54 | 2,514 |
| Two workers | 148.578 | 514.06 | 2,514 |
| Two workers | 162.304 | 531.98 | 2,514 |
| Serial | 285.939 | 379.57 | 2,514 |

All four runs passed exactly the same 2,514 test IDs once each.
The two-worker mean was 155.4 seconds against 285.2 seconds
serially, 45.5% less time with a higher memory peak. These four
local observations estimate the tradeoff on one machine. GitHub runner
load, installed versions and future test costs may change the result.

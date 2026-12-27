# # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #
#                                                                           #
#   OpenBench is a chess engine testing framework by Andrew Grant.          #
#   <https://github.com/AndyGrant/OpenBench>  <andrew@grantnet.us>          #
#                                                                           #
#   OpenBench is free software: you can redistribute it and/or modify       #
#   it under the terms of the GNU General Public License as published by    #
#   the Free Software Foundation, either version 3 of the License, or       #
#   (at your option) any later version.                                     #
#                                                                           #
#   OpenBench is distributed in the hope that it will be useful,            #
#   but WITHOUT ANY WARRANTY; without even the implied warranty of          #
#   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the           #
#   GNU General Public License for more details.                            #
#                                                                           #
#   You should have received a copy of the GNU General Public License       #
#   along with this program.  If not, see <http://www.gnu.org/licenses/>.   #
#                                                                           #
# # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #

# The sole purpose of this module is to invoke run_benchmark().
#
#   - binary   : Relative path to, and including, the Binary File
#   - threads  : Number of concurrent benches to run
#   - sets     : Number of times to repeat this experiment
#   - expected : None, or an expected value, which if not matched raises Exceptions
#
# run_benchmark() may raise utils.OpenBenchBadBenchException, when the engine
# reports the wrong bench, or its more specific utils.OpenBenchBenchCrashedException
# when the engine crashes, hangs, or otherwise fails to report a bench at all.
# An associated error message, including the binary name, is included

import multiprocessing
import os
import queue
import re
import subprocess
import sys

## Local imports must only use "import x", never "from x import ..."

import utils

MAX_BENCH_TIME_SECONDS = 60
MAX_BENCH_OUTPUT_CHARS = 500 # Kept from each failed bench, to explain what happened

def parse_stream_output(stream):

    nps = bench = None # Search through output Stream
    for line in stream.decode('utf-8').strip().split('\n')[::-1]:

        # Convert non alpha-numerics to spaces
        line = re.sub(r'[^a-zA-Z0-9 ]+', ' ', line)

        # Multiple methods, including Ethereal and Stockfish
        nps_pattern   = r'(\d+\s+nps)|(nps\s+\d+)|(nodes second\s+\d+)'
        bench_pattern = r'(\d+\s+nodes)|(nodes\s+\d+)|(nodes searched\s+\d+)'

        # Search for and set only once the NPS and Bench values
        re_nps = re.search(nps_pattern, line, re.IGNORECASE)
        re_bench = re.search(bench_pattern, line, re.IGNORECASE)

        # Set, but don't override
        if re_nps: nps = nps if nps else re_nps.group()
        if re_bench: bench = bench if bench else re_bench.group()

    # Parse out the integer portion from our matches
    nps   = int(re.search(r'\d+', nps  ).group()) if nps   else None
    bench = int(re.search(r'\d+', bench).group()) if bench else None
    return (bench, nps)

def single_core_bench(binary, outqueue):

    cmd = ['./%s' % (binary), 'bench']

    try: # Launch the bench and wait for results
        process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        stdout, stderr = process.communicate()
        tail = stdout.decode('utf-8', 'replace')[-MAX_BENCH_OUTPUT_CHARS:]
        details = 'Exit code %s. Output ends with:\n%s' % (process.returncode, tail)
        outqueue.put((*parse_stream_output(stdout), details))

    except Exception as error: # Signal an error with (None, None)
        outqueue.put((None, None, repr(error)))

def multi_core_bench(binary, threads):

    outqueue = multiprocessing.Queue()

    processes = [
        multiprocessing.Process(
            target=single_core_bench, args=(binary, outqueue))
        for ii in range(threads)
    ]

    for process in processes:
        process.start()

    try: # Every process deposits exactly one result into the Queue
        return [outqueue.get(timeout=MAX_BENCH_TIME_SECONDS) for ii in range(threads)]

    except queue.Empty: # Force kill the engine, thus causing the processes to finish
        utils.kill_process_by_name(binary)
        raise utils.OpenBenchBenchCrashedException(
            '[%s] Bench Exceeded Max Duration' % (os.path.basename(binary)),
            'No result within %d seconds' % (MAX_BENCH_TIME_SECONDS))

    finally: # Join everything to avoid zombie processes
        for process in processes:
            process.join()

def run_benchmark(binary, threads, sets, expected=None):

    engine = os.path.basename(binary)

    benches, speeds, failures = [], [], []
    for ii in range(sets):
        for bench, speed, details in multi_core_bench(binary, threads):
            benches.append(bench); speeds.append(speed)
            if bench is None or speed is None: failures.append(details)

    if failures:
        logs = '%d of %d benches failed. The first one:\n%s' % (len(failures), len(benches), failures[0])
        raise utils.OpenBenchBenchCrashedException('[%s] Failed to Execute Benchmark' % (engine), logs)

    if len(set(benches)) != 1:
        raise utils.OpenBenchBadBenchException('[%s] Non-Deterministic Benches' % (engine))

    if expected and expected != benches[0]:
        raise utils.OpenBenchBadBenchException('[%s] Wrong Bench: %d' % (engine, benches[0]))

    return sum(speeds) // len(speeds), benches[0]

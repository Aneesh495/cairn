## Real local-file archive acquisition and restore benchmark.
## No private data, device changes, or claim of uncached hardware throughput.
import std/[json, monotimes, times, os, tempfiles, strutils]
import cairn/[backup, repository, restore, prng, fsmeta]

proc elapsed(start: MonoTime): int64 =
  (getMonoTime() - start).inNanoseconds

proc archiveFileBytes(path: string): int64 =
  # File lengths, not filesystem block allocation.
  for file in walkDirRec(path):
    result += getFileSize(file)

proc trial(size: int; run: int): JsonNode =
  let root = createTempDir("cairn-archive-bench-", "")
  defer: cleanupTree(root)
  let source = root / "source"
  let archive = root / "archive"
  let target = root / "restore"
  createDir(source)
  var rng = Prng(state: 0x61726368697665'u64)
  let binary = rng.bytes(size)
  let repeated = repeat("deterministic sample\0", size div 20)
  let names = ["binary", "duplicate", "repeated", "empty"]
  let contents = [binary, binary, repeated, ""]
  var logical = 0
  for i, name in names:
    writeFile(source / name, contents[i])
    logical += contents[i].len

  let repo = initialize(archive)
  let startFirst = getMonoTime()
  let first = repo.backup(source, "first")
  let firstNs = elapsed(startFirst)
  let firstBytes = archiveFileBytes(archive)
  let startRepeat = getMonoTime()
  let again = repo.backup(source, "repeat")
  let repeatNs = elapsed(startRepeat)
  let repeatBytes = archiveFileBytes(archive)
  let startRestore = getMonoTime()
  let restored = repo.restore("repeat", target)
  let restoreNs = elapsed(startRestore)

  # Verification outside the measured phases. The backup and restore APIs
  # themselves still include their normal integrity and publication checks.
  doAssert first.stats.logicalBytes == logical and again.stats.logicalBytes == logical
  doAssert first.stats.files == names.len and again.stats.files == names.len
  doAssert first.stats.packetsWritten > 0 and again.stats.packetsWritten == 0
  doAssert again.stats.packetsReused > 0
  doAssert restored.files == names.len and restored.bytes == logical
  for i, name in names:
    doAssert readFile(target / name) == contents[i]
  doAssert firstNs >= 0 and repeatNs >= 0 and restoreNs >= 0
  %*{"trial": run, "logical_bytes": logical, "files": names.len,
     "first_backup": {"elapsed_ns": firstNs, "packets_written": first.stats.packetsWritten,
                      "packets_reused": first.stats.packetsReused, "archive_file_bytes": firstBytes},
     "repeat_backup": {"elapsed_ns": repeatNs, "packets_written": again.stats.packetsWritten,
                       "packets_reused": again.stats.packetsReused, "archive_file_bytes": repeatBytes},
     "restore_repeat": {"elapsed_ns": restoreNs, "verified_bytes": restored.bytes}}

proc main() =
  let smoke = paramCount() == 1 and paramStr(1) == "--smoke"
  if paramCount() != 0 and not smoke:
    quit("usage: archive-bench [--smoke]", 2)
  let size = if smoke: 32 * 1024 else: 2 * 1024 * 1024
  let trials = if smoke: 1 else: 3
  var measurements = newJArray()
  for run in 0..<trials:
    measurements.add trial(size, run + 1)
  echo $(%*{"schema": "cairn-archive-bench-v1",
     "mode": (if smoke: "smoke" else: "measurement"),
     "seed": "61726368697665", "binary_file_bytes": size,
     "cache_control": "uncontrolled; repeated restore may be warm",
     "storage_topology": "temporary repository and source on same filesystem",
     "geometry": "default 4+2", "post_timing_verification": "exact file bytes",
     "trials": measurements})

when isMainModule: main()

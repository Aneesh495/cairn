import std/[unittest, json, os]
import cairn/[statistics, backup, repository, manifest, capsule, locking, references, sha256, store]
import support

suite "archive storage accounting":
  test "logical and physical byte domains remain separate":
    let f = fixture()
    defer: f.cleanup
    let first = f.repo.repositoryStats
    check first["accounting_complete"].getBool
    check first["logical_bytes_readable_snapshots"].getBiggestInt == 28000
    check first["distinct_referenced_chunk_bytes"].getBiggestInt <= 16000
    check first["physical_packet_bytes_read"].getBiggestInt > 16000
    discard f.repo.backup(f.source, "second")
    let second = f.repo.repositoryStats
    check second["logical_bytes_readable_snapshots"].getBiggestInt == 56000
    check second["distinct_referenced_chunk_bytes"] == first["distinct_referenced_chunk_bytes"]
    check second["readable_snapshots"].getInt == 2
  test "missing volumes make physical accounting explicitly incomplete":
    let f = fixture()
    defer: f.cleanup
    removeDir(f.repo.volumePath(0))
    let stats = f.repo.repositoryStats
    check not stats["accounting_complete"].getBool
    check stats["absent_volumes"].len == 1

  test "missing packets on present volumes make accounting incomplete":
    let f = fixture()
    defer: f.cleanup
    let chunk = f.snapshot.manifest.entries[1].chunks[0]
    removeFile(f.repo.packetPath(chunk.id, 0))
    let stats = f.repo.repositoryStats
    check stats["unreadable_snapshots"].len == 0
    check stats["absent_volumes"].len == 0
    check stats["missing_packets"].getInt == 1
    check not stats["accounting_complete"].getBool

  test "unreadable snapshot contributes no readable logical or chunk totals":
    let f = fixture()
    defer: f.cleanup
    let before = f.repo.repositoryStats
    let firstChunk = f.snapshot.manifest.entries[1].chunks[0]
    # Synthetic damaged archival metadata, isolated inside the test fixture.
    # It includes a new chunk before a conflicting length, so a partial
    # accumulator would incorrectly count both bytes and a distinct chunk.
    let bad = Manifest(label: "zzz-inconsistent", createdNs: 1, source: "synthetic",
      entries: @[f.snapshot.manifest.entries[0],
        Entry(path: "fixture", kind: enFile, mode: 0o600,
          size: int64(firstChunk.length + 4), digest: sha256("fixture"),
          chunks: @[ChunkRef(id: sha256("new synthetic reference"), length: 3),
                    ChunkRef(id: firstChunk.id, length: firstChunk.length + 1)])])
    withRepoLock(f.repo.root, lmExclusive):
      let stored = f.repo.storeObject(okManifest, bad.encodeManifest)
      f.repo.publishReference(Reference(label: bad.label, manifestId: stored.id,
        repositoryId: f.repo.config.repositoryId))
    let after = f.repo.repositoryStats
    check after["unreadable_snapshots"].len == 1
    check after["readable_snapshots"] == before["readable_snapshots"]
    for field in ["logical_bytes_readable_snapshots", "file_versions",
                  "distinct_referenced_chunk_bytes", "distinct_referenced_chunks"]:
      check after[field] == before[field]
    check not after["accounting_complete"].getBool

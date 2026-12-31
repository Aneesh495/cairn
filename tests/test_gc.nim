import std/[unittest, os]
import cairn/[gc, repository, store, capsule, errors, references, backup, restore, prng, erasure]
import support

suite "fail-closed archive garbage collection":
  test "only unreachable objects are reclaimed":
    let f = fixture()
    defer: f.cleanup
    let orphan = f.repo.storeObject(okData, "orphan payload")
    let plan = f.repo.planGc
    check plan.garbage.len == 1
    check plan.garbage[0].id == orphan.id
    check plan.bytes == orphan.writtenBytes
    check decodeGcPlan(plan.encodeGcPlan) == plan
    check f.repo.applyGc(plan) == orphan.writtenBytes
    check f.repo.planGc.garbage.len == 0
    discard f.repo.restore("first", f.root / "restored")
    check readFile(f.root / "restored" / "a.bin") == readFile(f.source / "a.bin")
  test "new snapshot invalidates a previously generated plan":
    let f = fixture()
    defer: f.cleanup
    let orphan = f.repo.storeObject(okData, "orphan")
    let plan = f.repo.planGc
    discard f.repo.backup(f.source, "second")
    expect CairnError: discard f.repo.applyGc(plan)
    check fileExists(f.repo.packetPath(orphan.id, 0))
  test "missing volume or damaged root disables collection":
    let f = fixture()
    defer: f.cleanup
    removeDir(f.repo.volumePath(0))
    expect CairnError: discard f.repo.planGc
    expect CairnError: f.repo.forgetSnapshot("first")
  test "forget removes roots before later collection":
    let f = fixture()
    defer: f.cleanup
    f.repo.forgetSnapshot("first")
    check f.repo.referenceLabels.len == 0
    let plan = f.repo.planGc
    check plan.garbage.len > 0
    discard f.repo.applyGc(plan)
    check f.repo.objectIds.len == 0
  test "edited deletion list cannot pass application preflight":
    let f = fixture()
    defer: f.cleanup
    var plan = f.repo.planGc
    plan.garbage.add GarbageObject(id: f.snapshot.reference.manifestId)
    expect CairnError: discard f.repo.applyGc(plan)
  test "exclusive preflight eliminates a second full sweep payload read":
    let f = fixture()
    defer: f.cleanup
    var rng = Prng(state: 0x434149524e'u64)
    let orphan = f.repo.storeObject(okData, rng.bytes(262144))
    let plan = f.repo.planGc
    check plan.garbage.len == 1
    check plan.garbage[0].id == orphan.id
    var stats: GcIoStats
    check f.repo.applyGc(plan, stats) == plan.bytes
    check stats.sweepPacketChecks == plan.garbage[0].packets
    echo "GC sweep payload bytes: ", stats.sweepReadBytes, " verified reclaimed bytes: ", plan.bytes
    check stats.sweepReadBytes == 0
    check f.repo.planGc.garbage.len == 0
    discard f.repo.restore("first", f.root / "recovered")
    check readFile(f.root / "recovered" / "a.bin") == readFile(f.source / "a.bin")

  test "same-length packet changes invalidate the exact preimage":
    let f = fixture()
    defer: f.cleanup
    let orphan = f.repo.storeObject(okData, "orphan payload")
    let plan = f.repo.planGc
    let path = f.repo.packetPath(orphan.id, 0)
    var bytes = readFile(path)
    bytes[^1] = char(ord(bytes[^1]) xor 1)
    writeFile(path, bytes)
    expect CairnError: discard f.repo.applyGc(plan)
    for index in 0..<f.repo.config.geometry.total:
      check fileExists(f.repo.packetPath(orphan.id, index))

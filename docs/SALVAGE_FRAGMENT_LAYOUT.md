# Salvage outputs for completely missing files

The output directory distinguishes verified complete files from surviving byte ranges. Each range is classified only after verified source bytes have been loaded and the expected length checked. A missing range records its error and uses an empty fragment path; no placeholder content is created.

The per-file fragment directory is needed only when the first readable chunk is materialized. A wholly lost file therefore produces only its explicit missing-range metadata, with no empty per-file directory implying that some bytes survived. A healthy empty file remains a complete zero-length output, and a complete nonempty file removes its temporary fragments after digest verification. Destination write errors continue to propagate rather than being mistaken for missing source data.

The native real-filesystem regression loses every chunk of two deduplicated 12,000-byte files, verifies both lost classifications and their explicit errors, checks the independent intact and empty files, and asserts that the fragment container has no per-file entries. Existing partial-recovery cases validate actual fragment contents and offsets.

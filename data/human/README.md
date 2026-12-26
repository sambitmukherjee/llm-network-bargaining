# Human-comparison inputs

Appendix J compares the LLM results with human exchange-network studies. Some comparisons are reconstructed from external records; others use numerical estimates reported in publications.

## Supply four files

Obtain the following files from the recorded source locations, or use matching copies already available to you. Save them with exactly these names in one directory. Keep the three ZIP archives compressed.

| Required filename | Bytes | Recorded source location |
| --- | ---: | --- |
| `south_carolina_three.zip` | 177,479 | [South Carolina three-person archive](https://www.sscnet.ucla.edu/soc/groups/mathsoc/databank/jskvoretz2012/Three.php) |
| `south_carolina_four.zip` | 719,704 | [South Carolina four-person archive](https://www.sscnet.ucla.edu/soc/groups/mathsoc/databank/jskvoretz2012/Four.php) |
| `south_carolina_five.zip` | 474,133 | [South Carolina five-person archive](https://www.sscnet.ucla.edu/soc/groups/mathsoc/databank/jskvoretz2012/Five.php) |
| `charness_2007_corrected_data.txt` | 64,417 | [Corrected Charness data](https://gfrechette.com/data/Charness_2007b_data.txt) |

The source pages may use different download filenames; rename the files as listed. [sources.json](sources.json) gives each file's complete SHA-256 checksum. Current remote availability has not been confirmed. If a source is unavailable, reproduction requires an existing copy matching the recorded checksum.

From the repository root, replace the path below with your input directory:

```sh
.venv/bin/python reproduction/run.py inputs --human-inputs /path/to/human/files
```

The command checks all four files and copies them to ignored `outputs/acquired/human/`. It accepts existing matching copies and rejects changed contents. It never downloads or extracts them automatically. Then follow [Reproduce the paper](../../docs/reproduce_paper.md).

The raw external files and publisher PDFs are not included because redistribution permission has not been established.

## Included comparison definitions

| File | What it records |
| --- | --- |
| [cohorts.csv](cohorts.csv) | Which South Carolina runs are candidates for each comparison, with initial exclusions |
| [archive_mapping.csv](archive_mapping.csv) | Selected archive members, checksums, network structures and position mappings |
| [comparisons.json](comparisons.json) | Measures, protocols, samples, exclusions and uncertainty rules |
| [published_estimates.csv](published_estimates.csv) | Ten published estimates, their observation counts, uncertainty measures and source locations |
| [historical_ranges.json](historical_ranges.json) | Three approximate literature summaries and their source limitations |
| [literature_facts.json](literature_facts.json) | Five attributed related-work passages and the extent of their source verification |

For the source-specific reconstruction rules, observation units and access limits, see [Human-comparison methods](../../docs/data_and_methods.md#human-comparison-methods). The original participant records behind the fixed published estimates are not included or reconstructed.

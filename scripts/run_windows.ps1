param(
    [Parameter(Mandatory=$true)]
    [ValidateSet("doctor", "scan", "ocr", "retry-ocr", "apply-ocr-review", "clean", "correct-ocr", "detect-chapters", "merge-chapters", "import-wiki-glossary", "draft-glossary", "build-translation-glossary", "translate", "audit-translation", "review-translation", "sanitize-translation", "self-review", "write-readme", "review-pack", "agent-checklist", "export-docx", "sentence-bilingual", "cleanup", "first-chapter-review")]
    [string]$Step,

    [string]$Config = "assets\config.example.yaml",
    [string]$OutputDir = "",
    [int]$StartPage = 0,
    [int]$EndPage = 0,
    [int]$Chapter = 1,
    [switch]$IncludeVenvPycache,
    [string]$ManualWikiCsv = "",
    [string]$ManualWikiText = "",
    [string]$SeedGlossary = "",
    [switch]$UseDeepSeekGlossaryDraft,
    [string]$TranslationModel = "deepseek-v4-flash",
    [string]$ReviewModel = "deepseek-v4-pro",
    [string]$AlignmentModel = "deepseek-v4-pro",
    [int]$AlignmentWorkers = 3,
    [switch]$OnlyHardTranslationFailures
)

$ErrorActionPreference = "Stop"
$SkillRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $SkillRoot
$CacheRoot = Join-Path $SkillRoot ".cache"
$env:PADDLE_HOME = Join-Path $CacheRoot "paddle"
$env:PADDLEOCR_HOME = Join-Path $CacheRoot "paddleocr"
$env:PADDLE_PDX_CACHE_HOME = Join-Path $CacheRoot "paddlex"
$env:PADDLEX_HOME = Join-Path $CacheRoot "paddlex"
$env:HF_HOME = Join-Path $CacheRoot "huggingface"
$env:MODELSCOPE_CACHE = Join-Path $CacheRoot "modelscope"
$env:PIP_CACHE_DIR = Join-Path $CacheRoot "pip"
New-Item -ItemType Directory -Force -Path $CacheRoot,$env:PADDLE_HOME,$env:PADDLEOCR_HOME,$env:PADDLE_PDX_CACHE_HOME,$env:HF_HOME,$env:MODELSCOPE_CACHE,$env:PIP_CACHE_DIR | Out-Null

$PythonExe = ".\.venv\Scripts\python.exe"
if (-not (Test-Path $PythonExe)) {
    throw "Venv not found. Run scripts\install_windows.ps1 first."
}

switch ($Step) {
    "doctor" {
        & $PythonExe "scripts\doctor.py"
    }
    "scan" {
        & $PythonExe "scripts\book_pipeline.py" scan --config $Config
    }
    "ocr" {
        $args = @("scripts\ocr_paddle_book.py", "--config", $Config)
        if ($OutputDir) { $args += @("--output-dir", $OutputDir) }
        if ($StartPage -gt 0) { $args += @("--start-page", "$StartPage") }
        if ($EndPage -gt 0) { $args += @("--end-page", "$EndPage") }
        & $PythonExe @args
        $retryArgs = @("scripts\retry_low_confidence_ocr.py", "--config", $Config)
        if ($OutputDir) { $retryArgs += @("--output-dir", $OutputDir) }
        if ($StartPage -gt 0) { $retryArgs += @("--start-page", "$StartPage") }
        if ($EndPage -gt 0) { $retryArgs += @("--end-page", "$EndPage") }
        & $PythonExe @retryArgs
    }
    "retry-ocr" {
        $args = @("scripts\retry_low_confidence_ocr.py", "--config", $Config)
        if ($OutputDir) { $args += @("--output-dir", $OutputDir) }
        if ($StartPage -gt 0) { $args += @("--start-page", "$StartPage") }
        if ($EndPage -gt 0) { $args += @("--end-page", "$EndPage") }
        & $PythonExe @args
    }
    "apply-ocr-review" {
        if (-not $OutputDir) { throw "OutputDir is required for apply-ocr-review." }
        & $PythonExe "scripts\apply_ocr_retry_review.py" --output-dir $OutputDir
        & $PythonExe "scripts\build_review_pack.py" --output-dir $OutputDir
        & $PythonExe "scripts\write_agent_checklist.py" --output-dir $OutputDir
    }
    "clean" {
        if (-not $OutputDir) { throw "OutputDir is required for clean." }
        & $PythonExe "scripts\clean_ocr_japanese.py" `
            --input-dir (Join-Path $OutputDir "03_ordered_jp") `
            --output-dir (Join-Path $OutputDir "04_cleaned_jp") `
            --glossary-csv (Join-Path $OutputDir "05_glossary\glossary_candidates.csv") `
            --warnings-md (Join-Path $OutputDir "logs\cleanup_warnings.md")
    }
    "detect-chapters" {
        if (-not $OutputDir) { throw "OutputDir is required for detect-chapters." }
        & $PythonExe "scripts\detect_chapters.py" `
            --input-dir (Join-Path $OutputDir "04_cleaned_jp") `
            --output (Join-Path $OutputDir "00_manifest\chapter_boundaries.json")
    }
    "correct-ocr" {
        if (-not $OutputDir) { throw "OutputDir is required for correct-ocr." }
        & $PythonExe "scripts\correct_ocr_japanese.py" `
            --input (Join-Path $OutputDir "04_cleaned_jp") `
            --output-dir (Join-Path $OutputDir "04_corrected_jp") `
            --report (Join-Path $OutputDir "logs\ocr_corrections.csv")
    }
    "merge-chapters" {
        if (-not $OutputDir) { throw "OutputDir is required for merge-chapters." }
        & $PythonExe "scripts\merge_chapter_pages.py" `
            --input-dir (Join-Path $OutputDir "04_cleaned_jp") `
            --boundaries (Join-Path $OutputDir "00_manifest\chapter_boundaries.json") `
            --output-dir (Join-Path $OutputDir "04_cleaned_jp") `
            --chapter $Chapter
    }
    "import-wiki-glossary" {
        if (-not $OutputDir) { throw "OutputDir is required for import-wiki-glossary." }
        $args = @(
            "scripts\import_wiki_glossary.py",
            "--terms-csv", (Join-Path $OutputDir "05_glossary\glossary_candidates.csv"),
            "--output", (Join-Path $OutputDir "05_glossary\wiki_glossary_candidates.csv")
        )
        if ($ManualWikiCsv) { $args += @("--manual-csv", $ManualWikiCsv) }
        if ($ManualWikiText) { $args += @("--manual-text", $ManualWikiText) }
        if ($ManualWikiCsv -or $ManualWikiText) { $args += @("--offline") }
        & $PythonExe @args
    }
    "draft-glossary" {
        if (-not $OutputDir) { throw "OutputDir is required for draft-glossary." }
        $args = @(
            "scripts\draft_glossary.py",
            "--candidates-csv", (Join-Path $OutputDir "05_glossary\glossary_candidates.csv"),
            "--output", (Join-Path $OutputDir "05_glossary\glossary_draft.csv")
        )
        $wiki = Join-Path $OutputDir "05_glossary\wiki_glossary_candidates.csv"
        if (Test-Path $wiki) { $args += @("--wiki-csv", $wiki) }
        if ($SeedGlossary) { $args += @("--seed-csv", $SeedGlossary) }
        if ($UseDeepSeekGlossaryDraft) { $args += @("--deepseek") }
        & $PythonExe @args
    }
    "build-translation-glossary" {
        if (-not $OutputDir) { throw "OutputDir is required for build-translation-glossary." }
        & $PythonExe "scripts\build_translation_glossary.py" `
            --input (Join-Path $OutputDir "05_glossary\glossary_draft.csv") `
            --output (Join-Path $OutputDir "05_glossary\glossary_for_translation.txt") `
            --rejected-csv (Join-Path $OutputDir "05_glossary\glossary_for_translation_rejected.csv")
    }
    "translate" {
        if (-not $OutputDir) { throw "OutputDir is required for translate." }
        $translationDir = Join-Path $OutputDir "06_translated_zh"
        & $PythonExe "scripts\translate_chapters_deepseek.py" `
            --input-dir (Join-Path $OutputDir "04_corrected_jp") `
            --output-dir $translationDir `
            --glossary (Join-Path $OutputDir "05_glossary\glossary_for_translation.txt") `
            --model $TranslationModel
        & $PythonExe "scripts\audit_translation_chunks.py" --output-dir $OutputDir
        & $PythonExe "scripts\self_review_book.py" --output-dir $OutputDir
    }
    "audit-translation" {
        if (-not $OutputDir) { throw "OutputDir is required for audit-translation." }
        & $PythonExe "scripts\audit_translation_chunks.py" --output-dir $OutputDir
        & $PythonExe "scripts\self_review_book.py" --output-dir $OutputDir
    }
    "review-translation" {
        if (-not $OutputDir) { throw "OutputDir is required for review-translation." }
        $reviewArgs = @(
            "scripts\review_translation_chunks.py",
            "--output-dir", $OutputDir,
            "--glossary", (Join-Path $OutputDir "05_glossary\glossary_for_translation.txt"),
            "--model", $ReviewModel
        )
        if ($OnlyHardTranslationFailures) { $reviewArgs += "--only-hard-failures" }
        & $PythonExe @reviewArgs
        & $PythonExe "scripts\sanitize_translation_chunks.py" --output-dir $OutputDir
        & $PythonExe "scripts\audit_translation_chunks.py" --output-dir $OutputDir
        & $PythonExe "scripts\self_review_book.py" --output-dir $OutputDir
    }
    "sanitize-translation" {
        if (-not $OutputDir) { throw "OutputDir is required for sanitize-translation." }
        & $PythonExe "scripts\sanitize_translation_chunks.py" --output-dir $OutputDir
        & $PythonExe "scripts\audit_translation_chunks.py" --output-dir $OutputDir
        & $PythonExe "scripts\self_review_book.py" --output-dir $OutputDir
    }
    "self-review" {
        if (-not $OutputDir) { throw "OutputDir is required for self-review." }
        & $PythonExe "scripts\self_review_book.py" --output-dir $OutputDir
    }
    "write-readme" {
        if (-not $OutputDir) { throw "OutputDir is required for write-readme." }
        & $PythonExe "scripts\write_output_readme.py" --output-dir $OutputDir
    }
    "review-pack" {
        if (-not $OutputDir) { throw "OutputDir is required for review-pack." }
        & $PythonExe "scripts\build_review_pack.py" --output-dir $OutputDir
    }
    "agent-checklist" {
        if (-not $OutputDir) { throw "OutputDir is required for agent-checklist." }
        & $PythonExe "scripts\write_agent_checklist.py" --output-dir $OutputDir
    }
    "sentence-bilingual" {
        if (-not $OutputDir) { throw "OutputDir is required for sentence-bilingual." }
        & $PythonExe "scripts\align_bilingual_chunks.py" `
            --output-dir $OutputDir `
            --model $AlignmentModel `
            --workers $AlignmentWorkers
        if ($LASTEXITCODE -ne 0) { throw "Sentence alignment failed." }
        & $PythonExe "scripts\export_sentence_bilingual_docx.py" `
            --output-dir $OutputDir
        if ($LASTEXITCODE -ne 0) { throw "Sentence bilingual DOCX export failed." }
        & $PythonExe "scripts\build_review_pack.py" --output-dir $OutputDir
        & $PythonExe "scripts\write_agent_checklist.py" --output-dir $OutputDir
    }
    "export-docx" {
        if (-not $OutputDir) { throw "OutputDir is required for export-docx." }
        $prefix = "ch{0:D3}" -f $Chapter
        $jp = Join-Path $OutputDir ("04_corrected_jp\chapter_{0:D2}.jp.md" -f $Chapter)
        $zh = Join-Path $OutputDir ("06_translated_zh\chapter_{0:D2}.zh.md" -f $Chapter)
        $args = @(
            "scripts\export_docx_chapter.py",
            "--title", ("Chapter {0}" -f $Chapter),
            "--jp", $jp,
            "--output-dir", (Join-Path $OutputDir "chapters"),
            "--prefix", $prefix
        )
        if (Test-Path $zh) { $args += @("--zh", $zh) }
        & $PythonExe @args
    }
    "cleanup" {
        $args = @("scripts\cleanup_runtime.py", "--runtime")
        if ($OutputDir) { $args += @("--output-dir", $OutputDir) }
        if ($IncludeVenvPycache) { $args += @("--include-venv-pycache") }
        & $PythonExe @args
    }
    "first-chapter-review" {
        if (-not $OutputDir) { throw "OutputDir is required for first-chapter-review." }
        & $PythonExe "scripts\book_pipeline.py" scan --config $Config
        $ocrArgs = @("scripts\ocr_paddle_book.py", "--config", $Config, "--output-dir", $OutputDir)
        if ($StartPage -gt 0) { $ocrArgs += @("--start-page", "$StartPage") }
        if ($EndPage -gt 0) { $ocrArgs += @("--end-page", "$EndPage") }
        & $PythonExe @ocrArgs
        $retryArgs = @("scripts\retry_low_confidence_ocr.py", "--config", $Config, "--output-dir", $OutputDir)
        if ($StartPage -gt 0) { $retryArgs += @("--start-page", "$StartPage") }
        if ($EndPage -gt 0) { $retryArgs += @("--end-page", "$EndPage") }
        & $PythonExe @retryArgs
        & $PythonExe "scripts\clean_ocr_japanese.py" `
            --input-dir (Join-Path $OutputDir "03_ordered_jp") `
            --output-dir (Join-Path $OutputDir "04_cleaned_jp") `
            --glossary-csv (Join-Path $OutputDir "05_glossary\glossary_candidates.csv") `
            --warnings-md (Join-Path $OutputDir "logs\cleanup_warnings.md")
        & $PythonExe "scripts\correct_ocr_japanese.py" `
            --input (Join-Path $OutputDir "04_cleaned_jp") `
            --output-dir (Join-Path $OutputDir "04_corrected_jp") `
            --report (Join-Path $OutputDir "logs\ocr_corrections.csv")
        & $PythonExe "scripts\detect_chapters.py" `
            --input-dir (Join-Path $OutputDir "04_corrected_jp") `
            --output (Join-Path $OutputDir "00_manifest\chapter_boundaries.json")
        $draftArgs = @(
            "scripts\draft_glossary.py",
            "--candidates-csv", (Join-Path $OutputDir "05_glossary\glossary_candidates.csv"),
            "--output", (Join-Path $OutputDir "05_glossary\glossary_draft.csv")
        )
        $wiki = Join-Path $OutputDir "05_glossary\wiki_glossary_candidates.csv"
        if (Test-Path $wiki) { $draftArgs += @("--wiki-csv", $wiki) }
        & $PythonExe @draftArgs
        & $PythonExe "scripts\build_translation_glossary.py" `
            --input (Join-Path $OutputDir "05_glossary\glossary_draft.csv") `
            --output (Join-Path $OutputDir "05_glossary\glossary_for_translation.txt") `
            --rejected-csv (Join-Path $OutputDir "05_glossary\glossary_for_translation_rejected.csv")
        & $PythonExe "scripts\merge_chapter_pages.py" `
            --input-dir (Join-Path $OutputDir "04_corrected_jp") `
            --boundaries (Join-Path $OutputDir "00_manifest\chapter_boundaries.json") `
            --output-dir (Join-Path $OutputDir "04_corrected_jp") `
            --chapter $Chapter
        $prefix = "ch{0:D3}" -f $Chapter
        & $PythonExe "scripts\export_docx_chapter.py" `
            --title ("Chapter {0}" -f $Chapter) `
            --jp (Join-Path $OutputDir ("04_corrected_jp\chapter_{0:D2}.jp.md" -f $Chapter)) `
            --output-dir (Join-Path $OutputDir "chapters") `
            --prefix $prefix
        & $PythonExe "scripts\write_output_readme.py" --output-dir $OutputDir
        & $PythonExe "scripts\build_review_pack.py" --output-dir $OutputDir
        & $PythonExe "scripts\write_agent_checklist.py" --output-dir $OutputDir
        & $PythonExe "scripts\cleanup_runtime.py" --output-dir $OutputDir --runtime
    }
}

$ErrorActionPreference = 'Stop'
$rag = Join-Path $HOME 'financial-rag'
$files = @('storage/index.faiss','storage/documents.json','storage/index_info.json')
$hashes = foreach ($file in $files) { (Get-FileHash (Join-Path $rag $file) -Algorithm SHA256).Hash }
$commit = git -C $rag rev-parse HEAD
if ($LASTEXITCODE -ne 0) { throw 'Cannot read RAG commit' }
# Refuse dirty tracked code: otherwise the commit would not identify the pipeline.
$dirty = git -C $rag status --porcelain --untracked-files=no
if ($LASTEXITCODE -ne 0 -or $dirty) { throw 'RAG tracked files must be clean' }
# If changing runtime model/prompt settings, set RAG_CONFIG_REV to a new value.
$config = if ($env:RAG_CONFIG_REV) { $env:RAG_CONFIG_REV } else { 'released-defaults' }
$env:RAG_CACHE_VERSION = "$commit|$($hashes -join '|')|$config"
& "$PSScriptRoot\.venv\Scripts\python.exe" -m uvicorn gateway:app --host 127.0.0.1 --port 8001

@echo off
setlocal enabledelayedexpansion
title Elephant Movement Ecology

:main_menu
cls
echo.
echo  ============================================================
echo   Elephant Movement Ecology - Bhutan
echo  ============================================================
echo.
echo    1.  Run PYTHON analysis pipeline
echo    2.  Run R analysis pipeline (ctmm AKDE + amt iSSF)
echo    3.  Download environmental data (Earth Engine)
echo    4.  Check download / run status
echo    5.  Generate manuscript (Python)
echo    6.  Render Quarto report (R)
echo    7.  Clean up logs and temp files
echo    8.  Exit
echo.
choice /C 12345678 /M "Select option"

if errorlevel 8 goto :eof
if errorlevel 7 goto cleanup
if errorlevel 6 goto quarto_report
if errorlevel 5 goto manuscript
if errorlevel 4 goto download_status
if errorlevel 3 goto download_env
if errorlevel 2 goto r_pipeline
if errorlevel 1 goto run_pipeline


:: ============================================================
:run_pipeline
:: ============================================================
cls
echo.
echo  ============================================================
echo   Run Analysis Pipeline
echo  ============================================================
echo.

python --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python not found on PATH. Install Python 3.10+ and retry.
    pause
    goto main_menu
)

if not exist "venv" (
    echo Creating virtual environment...
    python -m venv venv
    if errorlevel 1 ( pause & goto main_menu )
)

call venv\Scripts\activate.bat
if errorlevel 1 ( pause & goto main_menu )

echo Installing / updating dependencies...
python -m pip install --quiet --upgrade pip
python -m pip install --quiet -e ".[dev]"
if errorlevel 1 (
    echo ERROR: Dependency installation failed.
    pause
    goto main_menu
)

echo.
echo Select pipeline run mode:
echo   1. Full pipeline (all steps)
echo   2. Run from a specific step
echo   3. Run specific steps only
echo.
choice /C 123 /M "Select mode"

if errorlevel 3 (
    set /p STEP_LIST=Enter step IDs separated by spaces (e.g. 01 03 09):
    set PIPELINE_ARGS=--steps !STEP_LIST!
) else if errorlevel 2 (
    set /p FROM_STEP=Start from step ID (e.g. 05):
    set PIPELINE_ARGS=--from !FROM_STEP!
) else (
    set PIPELINE_ARGS=
)

echo.
echo Running pipeline...
echo.
python run_pipeline.py !PIPELINE_ARGS!
set EXIT_CODE=%ERRORLEVEL%

echo.
if %EXIT_CODE% EQU 0 (
    echo Pipeline complete. Outputs in 02_data\processed_data\ and 04_outputs\
) else (
    echo Pipeline failed. See 04_outputs\python\reports\pipeline_execution_summary.json
)

pause
goto main_menu


:: ============================================================
:r_pipeline
:: ============================================================
cls
echo.
echo  ============================================================
echo   R Analysis Pipeline (ctmm AKDE + amt iSSF)
echo  ============================================================
echo.

where Rscript >nul 2>&1
if errorlevel 1 (
    echo ERROR: Rscript not found on PATH.
    echo Install R from https://cran.r-project.org/ and add to PATH.
    pause
    goto main_menu
)

if not exist "00_governance\config.yml" (
    echo ERROR: R governance config not found: 00_governance\config.yml
    pause
    goto main_menu
)

echo.
echo Select R pipeline run mode:
echo   1. Full pipeline (all steps 01-21)
echo   2. Run from a specific step
echo   3. Run specific steps only
echo.
choice /C 123 /M "Select mode"

if errorlevel 3 (
    set /p STEP_LIST=Enter step IDs separated by spaces (e.g. 01 08 10):
    set R_ARGS=--steps !STEP_LIST!
) else if errorlevel 2 (
    set /p FROM_STEP=Start from step ID (e.g. 05):
    set R_ARGS=--from !FROM_STEP!
) else (
    set R_ARGS=
)

echo.
echo Running R pipeline...
echo.
Rscript --vanilla 04_workflows\99_run_pipeline.R !R_ARGS!
set EXIT_CODE=%ERRORLEVEL%

echo.
if %EXIT_CODE% EQU 0 (
    echo R Pipeline complete. Outputs in 04_outputs\r\runs\
) else (
    echo R Pipeline failed. Check the run directory in 04_outputs\r\runs\
)

pause
goto main_menu


:: ============================================================
:quarto_report
:: ============================================================
cls
echo.
echo  ============================================================
echo   Quarto Report Renderer (R)
echo  ============================================================
echo.

where quarto >nul 2>&1
if errorlevel 1 (
    echo WARNING: Quarto CLI not found on PATH.
    echo Install from https://quarto.org/docs/get-started/
    echo.
    echo You can still render from RStudio if installed.
    pause
    goto main_menu
)

echo.
echo Rendering manuscript and supplementary material...
echo.
quarto render 05_reports_quarto\manuscript.qmd --to html
quarto render 05_reports_quarto\supplementary.qmd --to html

echo.
echo Reports saved to 05_reports_quarto\_output\
pause
goto main_menu


:: ============================================================
:download_env
:: ============================================================
cls
echo.
echo  ============================================================
echo   Earth Engine Environmental Data Downloader
echo  ============================================================
echo.

python --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python not found.
    pause
    goto main_menu
)

python -c "import ee; import geemap" >nul 2>&1
if errorlevel 1 (
    echo Installing Earth Engine packages...
    pip install earthengine-api geemap
    if errorlevel 1 ( echo ERROR: Install failed. & pause & goto main_menu )
)

echo.
echo Select dataset:
echo   1. ALL datasets (recommended for first run)
echo   2. NDVI / EVI
echo   3. Elevation (DEM)
echo   4. Climate (rainfall + temperature)
echo   5. Land cover
echo   6. Hydrology
echo   7. Human modification
echo   8. Custom selection
echo.
choice /C 12345678 /M "Select dataset"

if errorlevel 8 (
    echo.
    echo Options: ndvi elevation rainfall temperature land_cover surface_water human_modification
    set /p DATASET_INPUT=Datasets (space-separated):
    set DATASETS=--datasets !DATASET_INPUT!
) else if errorlevel 7 (
    set DATASETS=--datasets human_modification
) else if errorlevel 6 (
    set DATASETS=--datasets surface_water
) else if errorlevel 5 (
    set DATASETS=--datasets land_cover
) else if errorlevel 4 (
    set DATASETS=--datasets rainfall temperature
) else if errorlevel 3 (
    set DATASETS=--datasets elevation
) else if errorlevel 2 (
    set DATASETS=--datasets ndvi
) else (
    set DATASETS=--all
)

echo.
choice /C YN /M "Use default date range 2020-01-01 to 2024-12-31"
if errorlevel 2 (
    set /p START_DATE=Start date (YYYY-MM-DD):
    set /p END_DATE=End date (YYYY-MM-DD):
    set DATE_ARGS=--start-date !START_DATE! --end-date !END_DATE!
) else (
    set DATE_ARGS=--start-date 2020-01-01 --end-date 2024-12-31
)

echo.
choice /C YN /M "Export monthly time-series"
if errorlevel 1 ( set MONTHLY=--monthly ) else ( set MONTHLY= )

echo.
choice /C NY /M "Overwrite existing files"
if errorlevel 2 ( set OVERWRITE=--overwrite ) else ( set OVERWRITE= )

echo.
choice /C YN /M "Resume from checkpoint"
if errorlevel 1 ( set RESUME=--resume ) else ( set RESUME= )

echo.
echo Starting download...
python 06_analysis\scripts\download_all_environmental_data.py !DATASETS! !DATE_ARGS! !MONTHLY! !OVERWRITE! !RESUME!

if errorlevel 1 (
    echo Download completed with errors. Check log above.
) else (
    echo Download completed successfully. Files in 02_data\raw_data\environmental_data\
)

pause
goto main_menu


:: ============================================================
:download_status
:: ============================================================
cls
echo.
echo  ============================================================
echo   Download Status Checker
echo  ============================================================
echo.
echo   1. Error logs
echo   2. Checkpoints (resume status)
echo   3. Manifests (download history)
echo   4. Pipeline run summaries
echo   5. Quick status
echo.
choice /C 12345 /M "Select option"

if errorlevel 5 goto ds_quick
if errorlevel 4 goto ds_pipeline
if errorlevel 3 goto ds_manifests
if errorlevel 2 goto ds_checkpoints
if errorlevel 1 goto ds_errors

:ds_errors
echo.
echo -- Error logs (04_outputs\python\error_logs\) --
if exist "04_outputs\python\error_logs\*.json" (
    dir /b /o-d "04_outputs\python\error_logs\*.json"
    echo.
    for /f "delims=" %%f in ('dir /b /o-d "04_outputs\python\error_logs\*.json" 2^>nul') do (
        echo === %%f ===
        type "04_outputs\python\error_logs\%%f"
        echo.
        goto :ds_errors_done
    )
    :ds_errors_done
) else (
    echo No error logs found.
)
pause & goto main_menu

:ds_checkpoints
echo.
echo -- Checkpoint (04_outputs\python\pipeline_state\checkpoints\) --
if exist "04_outputs\python\pipeline_state\checkpoints\ee_download_checkpoint.json" (
    type "04_outputs\python\pipeline_state\checkpoints\ee_download_checkpoint.json"
) else (
    echo No checkpoint found.
)
pause & goto main_menu

:ds_manifests
echo.
echo -- Manifests (04_outputs\python\pipeline_state\manifests\) --
if exist "04_outputs\python\pipeline_state\manifests\*.json" (
    dir /b "04_outputs\python\pipeline_state\manifests\*.json"
    echo.
    set /p mf=Enter filename to view (Enter for latest):
    if "!mf!"=="" (
        for /f "delims=" %%f in ('dir /b /o-d "04_outputs\python\pipeline_state\manifests\*.json" 2^>nul') do (
            type "04_outputs\python\pipeline_state\manifests\%%f"
            goto :ds_man_done
        )
        :ds_man_done
    ) else (
        type "04_outputs\python\pipeline_state\manifests\!mf!"
    )
) else (
    echo No manifests found.
)
pause & goto main_menu

:ds_pipeline
echo.
echo -- Pipeline run summaries --
if exist "04_outputs\python\reports\pipeline_execution_summary.json" (
    echo [PYTHON] pipeline:
    type "04_outputs\python\reports\pipeline_execution_summary.json"
    echo.
) else (
    echo [PYTHON] No pipeline summary found.
)
if exist "04_outputs\r\reports\pipeline_execution_summary_r.json" (
    echo.
    echo [R] pipeline:
    type "04_outputs\r\reports\pipeline_execution_summary_r.json"
    echo.
) else (
    echo [R] No R pipeline summary found.
)
pause & goto main_menu

:ds_quick
echo.
echo -- Quick status --
if exist "04_outputs\python\reports\pipeline_execution_summary.json" (
    echo Pipeline summary:
    powershell -Command "$s=Get-Content '04_outputs\python\reports\pipeline_execution_summary.json'|ConvertFrom-Json; Write-Host ('Status: '+$s.status); $s.steps|ForEach-Object{Write-Host ('['+$_.step_id+'] '+$_.script+' -> rc='+$_.returncode+' ('+$_.duration_seconds+'s)')}"
) else (
    echo No pipeline summary found.
)
echo.
if exist "04_outputs\python\pipeline_state\checkpoints\ee_download_checkpoint.json" (
    echo Download checkpoint found (can resume).
) else (
    echo No download checkpoint.
)
pause & goto main_menu


:: ============================================================
:manuscript
:: ============================================================
cls
echo.
echo  ============================================================
echo   Manuscript Generator
echo  ============================================================
echo.
echo   1. Markdown (for editing)
echo   2. LaTeX  (for journal submission)
echo   3. Both formats
echo.
choice /C 123 /M "Select format"

if errorlevel 3 ( set FORMAT=all ) else if errorlevel 2 ( set FORMAT=latex ) else ( set FORMAT=markdown )

echo.
python 06_analysis\scripts\generate_manuscript.py --format !FORMAT!

if errorlevel 1 (
    echo ERROR: Manuscript generation failed.
) else (
    echo Manuscript saved to 07_manuscripts\
    echo.
    echo Next steps:
    echo   1. Review and edit the draft
    echo   2. Add author names and affiliations
    echo   3. Update acknowledgments and funding
    echo   4. Verify all results and figure references
    echo   5. Format for target journal
)

pause
goto main_menu


:: ============================================================
:cleanup
:: ============================================================
cls
echo.
echo  ============================================================
echo   Clean Up Logs and Temp Files
echo  ============================================================
echo.
echo  This will delete:
echo    - Error logs        (04_outputs\python\error_logs\*.json)
echo    - Manifests         (04_outputs\python\pipeline_state\manifests\*.json)
echo    - Checkpoints       (04_outputs\python\pipeline_state\checkpoints\*.json)
echo    - Download logs     (04_outputs\python\reports\ee_download_*.log)
echo    - __pycache__ dirs
echo.
echo  QA reports and model files will NOT be deleted.
echo.
choice /C YN /M "Continue"
if errorlevel 2 ( goto main_menu )

echo.
if exist "04_outputs\python\error_logs\*.json"                    del /q "04_outputs\python\error_logs\*.json"                    & echo  Deleted error logs.
if exist "04_outputs\python\pipeline_state\manifests\*.json"      del /q "04_outputs\python\pipeline_state\manifests\*.json"      & echo  Deleted manifests.
if exist "04_outputs\python\pipeline_state\checkpoints\*.json"    del /q "04_outputs\python\pipeline_state\checkpoints\*.json"    & echo  Deleted checkpoints.
if exist "04_outputs\python\reports\ee_download_*.log"            del /q "04_outputs\python\reports\ee_download_*.log"            & echo  Deleted download logs.

for /d /r . %%d in (__pycache__) do (
    if exist "%%d" rd /s /q "%%d" 2>nul
)
echo  Deleted __pycache__ directories.

echo.
echo  Cleanup complete.
pause
goto main_menu

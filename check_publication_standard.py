import os
from PIL import Image
import struct

figures_dir = r"D:\elephant_movement_ecology\04_outputs\figures"
png_files = sorted([f for f in os.listdir(figures_dir) if f.endswith('.png')])

# Publication standards for different contexts
STANDARDS = {
    "Springer/Nature": {"min_dpi": 300, "min_width_px_1col": 900, "min_width_px_2col": 1800},
    "Elsevier": {"min_dpi": 300, "min_width_px_1col": 900, "min_width_px_2col": 1800},
    "Wiley": {"min_dpi": 300, "min_width_px_1col": 850, "min_width_px_2col": 1700},
    "Science/Nature": {"min_dpi": 300, "min_width_px_1col": 1100, "min_width_px_2col": 2200},
    "PLOS": {"min_dpi": 300, "min_width_px_1col": 900, "min_width_px_2col": 1800},
    "Screen/Presentations": {"min_dpi": 72, "min_width_px_1col": 800, "min_width_px_2col": 1600},
}

# Standard print sizes (inches at 300 DPI)
COLUMN_WIDTHS = {
    "Single column (8.5 cm / 3.35 in)": 3.35,
    "1.5 column (12 cm / 4.72 in)": 4.72,
    "Double column (17 cm / 6.69 in)": 6.69,
    "Full page width (21 cm / 8.27 in)": 8.27,
}

print("=" * 120)
print("PUBLICATION STANDARD ASSESSMENT FOR FIGURES")
print("=" * 120)
print()

# PNG files don't store DPI in a standard way like TIFF/JPEG
# But we can assess based on pixel dimensions vs intended print size
print("ASSESSMENT METHOD:")
print("- PNG files typically don't embed DPI metadata")
print("- Quality assessed by: pixel dimensions ÷ intended print size = effective DPI")
print("- Most journals require ≥300 DPI for color figures at final print size")
print()

results = []

for file in png_files:
    filepath = os.path.join(figures_dir, file)
    size_kb = os.path.getsize(filepath) / 1024
    
    with Image.open(filepath) as img:
        width, height = img.size
        
        # Calculate effective DPI for different print sizes
        dpi_single = width / 3.35  # single column
        dpi_double = width / 6.69  # double column
        
        # Determine print readiness
        issues = []
        passes = []
        
        # Check against 300 DPI standard
        if dpi_single >= 300:
            passes.append("300 DPI @ single col")
        elif dpi_single >= 200:
            issues.append(f"~{dpi_single:.0f} DPI @ single col (below 300)")
        else:
            issues.append(f"~{dpi_single:.0f} DPI @ single col (TOO LOW)")
        
        if dpi_double >= 300:
            passes.append("300 DPI @ double col")
        elif dpi_double >= 150:
            issues.append(f"~{dpi_double:.0f} DPI @ double col (acceptable for web)")
        else:
            issues.append(f"~{dpi_double:.0f} DPI @ double col (may be low)")
        
        # Aspect ratio check
        aspect = width / height if height > 0 else 0
        if aspect > 4 or aspect < 0.25:
            issues.append(f"Extreme aspect ratio ({aspect:.2f}:1)")
        
        # File size check for publication
        if size_kb < 30:
            issues.append("Very small file - may lack detail")
        elif size_kb > 5000:
            issues.append("Large file - may need compression for submission")
        
        # Color mode
        with Image.open(filepath) as img_check:
            if img_check.mode == 'P':
                issues.append("Palette mode - may not support smooth gradients")
            elif img_check.mode == '1':
                issues.append("1-bit mode - very low quality")
        
        status = "✅ PASS" if len(issues) == 0 else "⚠️ ISSUES" if len(issues) <= 2 else "❌ FAIL"
        
        results.append({
            'file': file,
            'width': width,
            'height': height,
            'size_kb': size_kb,
            'dpi_single': dpi_single,
            'dpi_double': dpi_double,
            'passes': passes,
            'issues': issues,
            'status': status
        })

# Print detailed results
print(f"{'Figure':<50} {'Dimensions':>12} {'DPI@1col':>10} {'DPI@2col':>10} {'Size':>8} {'Status':>10}")
print("-" * 120)

for r in results:
    dims = f"{r['width']}x{r['height']}"
    print(f"{r['file']:<50} {dims:>12} {r['dpi_single']:>10.0f} {r['dpi_double']:>10.0f} {r['size_kb']:>7.0f}KB {r['status']:>10}")

print()
print("=" * 120)
print("SUMMARY BY PUBLICATION STANDARD")
print("=" * 120)

# Count by status
pass_count = sum(1 for r in results if r['status'] == '✅ PASS')
issue_count = sum(1 for r in results if r['status'] == '⚠️ ISSUES')
fail_count = sum(1 for r in results if r['status'] == '❌ FAIL')

print(f"\n✅ Publication-ready: {pass_count}/{len(results)} ({pass_count/len(results)*100:.1f}%)")
print(f"⚠️ Minor issues: {issue_count}/{len(results)} ({issue_count/len(results)*100:.1f}%)")
print(f"❌ Not publication-ready: {fail_count}/{len(results)} ({fail_count/len(results)*100:.1f}%)")

# List issues
print("\n" + "-" * 120)
print("DETAILED ISSUES (for figures with problems)")
print("-" * 120)

for r in results:
    if r['issues']:
        print(f"\n{r['file']}:")
        for issue in r['issues']:
            print(f"  - {issue}")

# Recommendations
print("\n" + "=" * 120)
print("RECOMMENDATIONS")
print("=" * 120)

if pass_count == len(results):
    print("\n✅ ALL figures meet 300 DPI standard for single-column publication.")
    print("   These are publication-ready for most journals (Springer, Elsevier, Wiley, etc.)")
else:
    print(f"\n⚠️ {fail_count + issue_count} figures need attention before submission.")
    print("   Recommendations:")
    print("   1. For figures below 300 DPI: Regenerate with higher dpi parameter (e.g., plt.savefig('file.png', dpi=300))")
    print("   2. Consider converting to TIFF or PDF for final submission (some journals prefer)")
    print("   3. Ensure colorblind-friendly palettes (use viridis, not jet/rainbow)")
    print("   4. Check font sizes are readable at print size (≥8pt at final size)")
    print("   5. Add scale bars to maps")

print("\n" + "=" * 120)
print("JOURNAL-SPECIFIC COMPATIBILITY")
print("=" * 120)

for journal, std in STANDARDS.items():
    compatible = sum(1 for r in results if r['dpi_single'] >= std['min_dpi'] or 'Screen' in journal)
    pct = compatible / len(results) * 100
    status = "✅" if pct >= 90 else "⚠️" if pct >= 70 else "❌"
    print(f"{status} {journal:<30} {compatible}/{len(results)} figures compatible ({pct:.0f}%)")

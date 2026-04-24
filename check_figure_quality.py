import os
from PIL import Image

figures_dir = r"D:\elephant_movement_ecology\04_outputs\figures"

# Get all PNG files
png_files = [f for f in os.listdir(figures_dir) if f.endswith('.png')]
png_files.sort()

print(f"Total figures: {len(png_files)}\n")
print(f"{'File':<55} {'Size (KB)':>10} {'Width':>7} {'Height':>7} {'Quality':>8}")
print("-" * 95)

quality_issues = []

for file in png_files:
    filepath = os.path.join(figures_dir, file)
    size_kb = os.path.getsize(filepath) / 1024
    
    try:
        with Image.open(filepath) as img:
            width, height = img.size
            mode = img.mode
            
            # Quality assessment
            quality = "Good"
            if size_kb < 10:
                quality = "Low"
                quality_issues.append(f"{file}: Very small file ({size_kb:.1f} KB) - may be blank or minimal")
            elif size_kb < 50:
                quality = "Medium"
                quality_issues.append(f"{file}: Small file ({size_kb:.1f} KB) - may lack detail")
            
            if width < 400 or height < 300:
                quality = "Low"
                quality_issues.append(f"{file}: Low resolution ({width}x{height})")
            
            if width < 800 or height < 600:
                if quality == "Good":
                    quality = "Medium"
            
            print(f"{file:<55} {size_kb:>10.1f} {width:>7} {height:>7} {quality:>8}")
    except Exception as e:
        print(f"{file:<55} {size_kb:>10.1f} {'ERROR':>7} {'':>7} {'':>8} - {str(e)[:50]}")
        quality_issues.append(f"{file}: Error opening - {str(e)}")

print("\n" + "=" * 95)
print("QUALITY SUMMARY")
print("=" * 95)

# File size statistics
sizes = []
for file in png_files:
    filepath = os.path.join(figures_dir, file)
    sizes.append(os.path.getsize(filepath) / 1024)

print(f"Total files: {len(png_files)}")
print(f"Average size: {sum(sizes)/len(sizes):.1f} KB")
print(f"Min size: {min(sizes):.1f} KB")
print(f"Max size: {max(sizes):.1f} KB")
print(f"Total size: {sum(sizes)/1024:.2f} MB")

if quality_issues:
    print(f"\n⚠ {len(quality_issues)} potential quality issues found:")
    for issue in quality_issues:
        print(f"  - {issue}")
else:
    print("\n✓ All figures appear to be of good quality!")

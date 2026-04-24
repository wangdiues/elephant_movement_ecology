import csv
f = r'E:\elephant_movement_ecology\04_outputs\R_runs\run_20260408_121518\01_ingest_standardize\clean_track.csv'
with open(f, 'r') as fh:
    reader = csv.reader(fh)
    header = next(reader)
    print('Columns:', header)

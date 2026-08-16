# -*- coding: utf-8 -*-
import difflib, sys

a = open('paper1_extract.txt', encoding='utf-8').read().split('\n')
b = open('paper2_extract.txt', encoding='utf-8').read().split('\n')

sm = difflib.SequenceMatcher(a=a, b=b, autojunk=False)
print("=== DIFF (paper1 -> paper2) ===")
for tag, i1, i2, j1, j2 in sm.get_opcodes():
    if tag == 'equal':
        continue
    if tag == 'replace':
        print(f"--- REPLACE paper1 lines {i1+1}-{i2}  with  paper2 lines {j1+1}-{j2} ---")
        for k in range(i1, i2):
            print("  - P1["+str(k+1)+"]: " + a[k][:160])
        for k in range(j1, j2):
            print("  + P2["+str(k+1)+"]: " + b[k][:160])
    elif tag == 'delete':
        print(f"--- DELETE paper1 lines {i1+1}-{i2} ---")
        for k in range(i1, i2):
            print("  - P1["+str(k+1)+"]: " + a[k][:160])
    elif tag == 'insert':
        print(f"--- INSERT paper2 lines {j1+1}-{j2} ---")
        for k in range(j1, j2):
            print("  + P2["+str(k+1)+"]: " + b[k][:160])

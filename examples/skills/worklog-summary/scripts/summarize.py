"""Deterministic CSV duration summary, no network access or external dependencies."""
import argparse
import csv
from decimal import Decimal, InvalidOperation, localcontext
import hashlib
import io
import json
from pathlib import Path
import tempfile


def summarize(source):
    with localcontext() as context:
        context.prec=64
        return summarize_bounded(source)


def summarize_bounded(source):
    if len(source)>2000000:raise ValueError('CSV exceeds 2 MB')
    rows=csv.DictReader(io.StringIO(source.decode('utf-8-sig'),newline=''))
    if not rows.fieldnames or len(rows.fieldnames)!=len(set(rows.fieldnames)) or not {'owner','seconds'}<=set(rows.fieldnames):
        raise ValueError('Unique columns including owner and seconds are required')
    totals={};count=0
    for row in rows:
        if None in row or any(v is None for v in row.values()):raise ValueError('Malformed CSV row')
        owner=row['owner'].strip()
        try:seconds=Decimal(row['seconds'])
        except InvalidOperation:raise ValueError('Invalid duration') from None
        if not owner or not seconds.is_finite() or seconds<0:raise ValueError('Expected owner and nonnegative finite duration')
        if len(row['seconds'])>32 or abs(seconds.as_tuple().exponent)>12:raise ValueError('Duration exceeds precision bounds')
        totals[owner]=totals.get(owner,Decimal(0))+seconds;count+=1
    return {'schema':1,'rows':count,'source_sha256':hashlib.sha256(source).hexdigest(),
            'seconds_by_owner':{name:format(value,'f') for name,value in sorted(totals.items())},
            'total_seconds':format(sum(totals.values(),Decimal(0)),'f')}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('source',type=Path);p.add_argument('output',type=Path);args=p.parse_args()
    if args.source.resolve()==args.output.resolve():raise ValueError('Output must differ from input')
    result=summarize(args.source.read_bytes());raw=json.dumps(result,ensure_ascii=False,sort_keys=True,indent=2)+'\n'
    with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=args.output.parent,delete=False) as stream:
        temporary=Path(stream.name);stream.write(raw)
    temporary.replace(args.output)
    print(json.dumps({'artifact':str(args.output),'sha256':hashlib.sha256(raw.encode()).hexdigest(),'rows':result['rows']}))


if __name__=='__main__':main()

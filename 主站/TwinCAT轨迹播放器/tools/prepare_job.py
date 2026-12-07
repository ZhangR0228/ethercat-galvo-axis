"""Convert the studio CSV into a preloaded PLC job. Never connects to hardware."""
from pathlib import Path
import argparse
import json
from job_format import Job, prepare_file

HERE = Path(__file__).resolve().parents[1]
ROOT = HERE.parents[1]
APP = ROOT/'上位机前处理'/'轨迹规划软件'
DEFAULT_CSV = APP/'发布'/'输出结果'/'最新结果'/'周期序列.csv'
if not DEFAULT_CSV.exists():
    DEFAULT_CSV = APP/'输出结果'/'最新结果'/'周期序列.csv'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('csv', type=Path, nargs='?', default=DEFAULT_CSV)
    parser.add_argument('--output', type=Path, default=HERE/'examples'/'sample.ifov')
    parser.add_argument('--inspect', type=Path, help='Only inspect an existing .ifov file')
    args = parser.parse_args()
    if args.inspect:
        job = Job.unpack(args.inspect.read_bytes())
        result = dict(points=len(job.points), cycle_us=job.cycle_us, job_id=job.job_id,
                      laser_request_points=sum(p.laser for p in job.points), first=job.points[0].__dict__, last=job.points[-1].__dict__)
    else:
        result = prepare_file(args.csv, args.output)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()

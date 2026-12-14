"""합성 CSV를 검사한 뒤 채널별 기준선과 영상별 지표를 계산한다."""
import argparse
import csv
import json
import re
from collections import defaultdict
from pathlib import Path

from metrics import DAY, HOUR, channel_medians, growth, rel_of, velocity

ROOT = Path(__file__).resolve().parent
SAMPLE = ROOT / "sample.csv"
PAGE = ROOT / "index.html"
FIELDS = ["channel", "clip", "before24", "before6", "views"]
TIMES = (0, 18 * HOUR, DAY)


def load(source):
    reader = csv.reader(source, strict=True)
    if next(reader, None) != FIELDS:
        raise ValueError("CSV 열 이름과 순서를 확인하세요.")
    rows = []
    seen = set()
    for row in reader:
        where = f"{reader.line_num}행: "
        if len(row) != len(FIELDS):
            raise ValueError(where + "열이 다섯 개여야 합니다.")
        channel, clip, *values = row
        if not re.fullmatch(r"[A-Z]", channel) or not re.fullmatch(channel + r"[0-9]{2}", clip):
            raise ValueError(where + "합성 채널과 영상 코드가 맞지 않습니다.")
        if clip in seen:
            raise ValueError(where + "중복 영상입니다.")
        seen.add(clip)
        if not all(re.fullmatch(r"[0-9]{0,12}", v) for v in values):
            raise ValueError(where + "조회수는 12자리 이하의 음이 아닌 정수 또는 빈칸입니다.")
        rows.append((channel, clip, tuple(int(v) if v else None for v in values)))
    if not rows:
        raise ValueError("분석할 영상이 없습니다.")
    return rows


def analyze(rows):
    # 원본 중앙값 함수의 세 칸 중 첫 칸만 사용한다. 기준선은 필터링 전에 고정한다.
    groups = defaultdict(list)
    for channel, _, counts in rows:
        groups[channel].append((counts[-1], None, None))
    medians = channel_medians(groups)
    result = []
    for channel, clip, counts in rows:
        med, n = medians[channel]
        views = counts[-1]
        points = [(t, v) for t, v in zip(TIMES, counts) if v is not None]
        # 현재값이 비면 과거 관측을 현재로 대체하지 않는다.
        result.append(dict(channel=channel, clip=clip, views=views, median=med, n=n,
                           rel=rel_of(views, med, n),
                           gain=growth(points, DAY, None) if views is not None else None,
                           speed=velocity(points) if views is not None else None,
                           history=counts))
    return sorted(result, key=lambda r: (r["rel"] is None, -(r["rel"] or 0), r["clip"]))


def render(html, rows):
    """독립 실행 문서의 JSON 구간만 교체한다."""
    marker = '<script type="application/json" id="snapshot">'
    if html.count(marker) != 1:
        raise ValueError("화면의 데이터 시작 표시를 확인하세요.")
    prefix, _, rest = html.partition(marker)
    _, end, suffix = rest.partition("</script>")
    if not end:
        raise ValueError("화면의 데이터 끝 표시를 확인하세요.")
    payload = json.dumps(rows, allow_nan=False).replace("<", r"\u003c")
    return prefix + marker + payload + end + suffix


def summary(rows):
    scored = sum(r["rel"] is not None for r in rows)
    print(f"합성 영상 {len(rows)}개 | 평소 대비 산출 {scored}개 | 미산출 {len(rows)-scored}개")
    print("영상   유효 수     중앙값      조회수    평소 대비     24시간 증가    시간당 증가")
    for row in rows:
        def fmt(key, digits=0):
            value = row[key]
            return "—" if value is None else f"{value:,.{digits}f}"
        print(f"{row['clip']} {row['n']:>8} {fmt('median'):>11} {fmt('views'):>11}"
              f" {fmt('rel', 3):>10} {fmt('gain'):>13} {fmt('speed', 1):>13}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--refresh", action="store_true", help="화면의 합성 분석 결과 갱신")
    options.add_argument("--json", action="store_true", help="전체 결과를 JSON으로 출력")
    args = parser.parse_args()
    try:
        with SAMPLE.open(encoding="utf-8", newline="") as source:
            rows = analyze(load(source))
        if args.refresh:
            if PAGE.is_symlink():
                raise ValueError("화면 파일은 일반 파일이어야 합니다.")
            html = PAGE.read_text(encoding="utf-8")
            updated = render(html, rows)
            if html != updated:
                PAGE.write_text(updated, encoding="utf-8")
            print("index.html에 합성 분석 결과를 반영했습니다.")
        elif args.json:
            print(json.dumps(rows, indent=2, allow_nan=False))
        else:
            summary(rows)
    except (csv.Error, ValueError) as error:
        parser.error(str(error))
    except OSError:
        parser.error("표본 또는 화면 파일의 위치와 읽기·쓰기 권한을 확인하세요.")


if __name__ == "__main__":
    main()

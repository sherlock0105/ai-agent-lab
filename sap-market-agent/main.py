"""Offline history/statistics for the Codex + Firecrawl SAP market agent."""
import argparse
from collections import Counter
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
import sys
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

KST = timezone(timedelta(hours=9))
ROOT = Path(__file__).resolve().parent
LIST_FIELDS = ('required_skills', 'preferred_skills', 'modules')
TEXT_FIELDS = ('employer', 'title', 'location', 'employment_type', 'experience',
               'salary', 'evidence', 'notes')


def canonical_url(value):
    p = urlsplit(value)
    if p.scheme != 'https' or not p.hostname or p.username or p.password:
        raise ValueError('출처는 인증정보 없는 HTTPS URL이어야 합니다.')
    host = p.hostname.lower()
    if host in ('m.jobkorea.co.kr', 'www.jobkorea.co.kr') and re.fullmatch(r'/Recruit/GI_Read/\d+', p.path, re.I):
        return 'https://www.jobkorea.co.kr/Recruit/GI_Read/' + p.path.rsplit('/', 1)[-1]
    if host.endswith('saramin.co.kr') and p.path in ('/zf_user/jobs/view', '/zf_user/jobs/relay/view'):
        identifier = dict(parse_qsl(p.query)).get('rec_idx', '')
        if identifier.isdigit():
            return 'https://www.saramin.co.kr/zf_user/jobs/view?rec_idx=' + identifier
    query = [(k, v) for k, v in parse_qsl(p.query) if not k.lower().startswith('utm_') and k.lower() not in ('sc', 'srsltid', 'fbclid', 'gclid')]
    return urlunsplit(('https', p.netloc.lower(), p.path.rstrip('/'), urlencode(sorted(query)), ''))


def normalize(payload):
    checked = datetime.fromisoformat(payload['checked_at'])
    if checked.tzinfo is None:
        raise ValueError('checked_at에는 시간대를 포함하세요.')
    day = checked.astimezone(KST).date()
    coverage = payload.get('coverage', 'partial')
    if coverage not in ('complete', 'partial', 'failed'):
        raise ValueError('coverage는 complete/partial/failed 중 하나입니다.')
    jobs = {}
    for raw in payload['jobs']:
        url = canonical_url(raw['url'])
        status = raw['status']
        if status not in ('open', 'closed', 'unverified'):
            raise ValueError('지원 상태는 open/closed/unverified 중 하나입니다.')
        job = {key: str(raw.get(key) or '미공개').strip() for key in TEXT_FIELDS}
        job.update(url=url, status=status)
        for key in LIST_FIELDS:
            values = raw.get(key, [])
            if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
                raise ValueError(f'{key}는 문자열 배열이어야 합니다.')
            job[key] = sorted(set(v.strip() for v in values if v.strip()))
        deadline = raw.get('deadline')
        job['deadline'] = date.fromisoformat(deadline).isoformat() if deadline else None
        if job['deadline'] and job['deadline'] < day.isoformat():
            job['status'] = 'closed'
        if job['status'] == 'open' and (not raw.get('evidence') or not raw.get('employer') or not raw.get('title')):
            raise ValueError('진행 중 공고에는 회사명/제목/접수 상태 근거가 필요합니다.')
        # Conflicting duplicates are unsafe to treat as open.
        if url in jobs and jobs[url] != job:
            job['status'] = 'unverified'
            job['notes'] = '중복 출처의 내용이 달라 재확인이 필요함'
        jobs[url] = job
    if coverage == 'failed' and any(j['status'] == 'open' for j in jobs.values()):
        raise ValueError('수집 실패 실행에 진행 중 공고를 넣을 수 없습니다.')
    return {'schema_version': 1, 'date': day.isoformat(), 'checked_at': checked.isoformat(),
            'coverage': coverage, 'scope': '대한민국 SAP 개발자 공개 채용공고 표본',
            'collection_notes': str(payload.get('collection_notes', '')),
            'analysis': str(payload.get('analysis', '분석 미작성')),
            'jobs': sorted(jobs.values(), key=lambda j: j['url'])}


def metrics(snapshot):
    active = [j for j in snapshot['jobs'] if j['status'] == 'open']
    return {'open': len(active), 'companies': len({j['employer'] for j in active}),
            'unverified': sum(j['status'] == 'unverified' for j in snapshot['jobs']),
            'closed': sum(j['status'] == 'closed' for j in snapshot['jobs']),
            **{key: dict(sorted(Counter(v for j in active for v in j[key]).items(),
                               key=lambda item: (-item[1], item[0]))) for key in LIST_FIELDS}}


def previous_snapshot(directory, day):
    paths = sorted(p for p in directory.glob('????-??-??.json') if p.stem < day)
    for path in reversed(paths):
        item = json.loads(path.read_text(encoding='utf-8-sig'))
        if item.get('coverage') != 'failed':
            return item
    return None


def changes(current, previous):
    if previous is None or current['coverage'] == 'failed':
        return None
    old = {j['url']: j for j in previous['jobs']}
    new = {j['url']: j for j in current['jobs']}
    return {'compared_to': previous['date'],
            'first_seen_open': [u for u, j in new.items() if j['status'] == 'open' and u not in old],
            'confirmed_closed': [u for u, j in new.items() if j['status'] == 'closed' and old.get(u, {}).get('status') == 'open'],
            'not_seen_today': [u for u, j in old.items() if j['status'] == 'open' and u not in new]}


def cell(text):
    return str(text).replace('|', '\\|').replace('\n', ' ').replace('<', '&lt;').replace('>', '&gt;').replace('[', '\\[').replace(']', '\\]')


def render(snapshot, stats, delta):
    lines = [f"# SAP 개발자 채용시장 브리핑 · {snapshot['date']}", '',
             f"확인: {snapshot['checked_at']} · 수집: {snapshot['coverage']}", '',
             '**아래 수치는 수집 표본입니다. 전체 채용시장 규모나 수요 증감을 뜻하지 않습니다.**', '',
             f"접수 중 {stats['open']}건 / 기업 {stats['companies']}곳 / 미확인 {stats['unverified']}건 / 마감 {stats['closed']}건", '',
             snapshot['collection_notes'], '', '## 이전 기록과 비교', '']
    if delta is None:
        lines += ['비교 가능한 이전 기록이 없거나 이번 수집이 실패했습니다. 증감은 판단하지 않습니다.']
    else:
        lines += [f"비교 기준: {delta['compared_to']}. 신규 관측은 새로 등록된 공고라는 뜻이 아닙니다.",
                  f"- 처음 관측한 진행 공고: {len(delta['first_seen_open'])}건",
                  f"- 마감 확인: {len(delta['confirmed_closed'])}건",
                  f"- 이번 수집에서 재관측하지 못함: {len(delta['not_seen_today'])}건 (마감으로 간주하지 않음)"]
    lines += ['', '## 기술·모듈 빈도', '', '| 구분 | 항목 | 공고 수 |', '|---|---|---:|']
    for key, label in [('required_skills', '필수'), ('preferred_skills', '우대'), ('modules', '모듈')]:
        for value, count in stats[key].items():
            lines.append(f'| {label} | {cell(value)} | {count} |')
    lines += ['', '각 공고에서 항목을 한 번만 집계합니다. 복수 모듈 공고는 여러 항목에 집계됩니다. 미공개는 추정하지 않습니다.', '',
              '## 진행 중 공고', '', '| 회사 / 공고 | 경력 | 모듈 | 고용 / 지역 | 급여 | 마감 |', '|---|---|---|---|---|---|']
    for j in snapshot['jobs']:
        if j['status'] != 'open':
            continue
        lines.append(f"| [{cell(j['employer'])} · {cell(j['title'])}]({j['url']}) | {cell(j['experience'])} | {cell(', '.join(j['modules']) or '미공개')} | {cell(j['employment_type'])} / {cell(j['location'])} | {cell(j['salary'])} | {j['deadline'] or '미공개'} |")
    lines += ['', '## 접수 상태 근거와 제외 기록', '']
    for j in snapshot['jobs']:
        lines.append(f"- [{cell(j['employer'])} · {cell(j['title'])}]({j['url']}) ({j['status']}): {cell(j['evidence'])}. {cell(j['notes'])}")
    lines += ['', '## 학습·업무 경험 방향', '', snapshot['analysis'], '',
              '원문 접수 상태를 지원 직전에 다시 확인하세요. 이 보고서는 지원·연락을 대신 수행하지 않습니다.', '']
    return '\n'.join(lines)


def archive(payload, directory):
    snapshot = normalize(payload)
    directory.mkdir(parents=True, exist_ok=True)
    stats = metrics(snapshot)
    delta = changes(snapshot, previous_snapshot(directory, snapshot['date']))
    snapshot['metrics'] = stats
    snapshot['changes'] = delta
    encoded = json.dumps(snapshot, ensure_ascii=False, indent=2) + '\n'
    json_path = directory / (snapshot['date'] + '.json')
    md_path = directory / (snapshot['date'] + '.md')
    # Re-running an identical date is safe; changed runs preserve earlier versions.
    if json_path.exists() and json_path.read_text(encoding='utf-8') != encoded:
        digest = hashlib.sha256(json_path.read_bytes()).hexdigest()[:12]
        revisions = directory / 'revisions'
        revisions.mkdir(exist_ok=True)
        (revisions / f'{snapshot["date"]}-{digest}.json').write_bytes(json_path.read_bytes())
    for path, content in [(json_path, encoded), (md_path, render(snapshot, stats, delta))]:
        temp = path.with_suffix(path.suffix + '.tmp')
        temp.write_text(content, encoding='utf-8')
        temp.replace(path)
    return json_path, md_path


def main():
    parser = argparse.ArgumentParser(description='Codex가 확인한 공고 JSON으로 날짜별 SAP 시장 보고서를 작성합니다. 네트워크/API 호출 없음.')
    parser.add_argument('--input', required=True, help='JSON 경로, stdin은 -')
    parser.add_argument('--archive-dir', type=Path, default=ROOT / 'reports')
    args = parser.parse_args()
    payload = json.load(sys.stdin) if args.input == '-' else json.loads(Path(args.input).read_text(encoding='utf-8-sig'))
    for path in archive(payload, args.archive_dir):
        print(path.resolve())


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    main()

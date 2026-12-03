# 다워니 — 손글씨 서술형 채점

학원 강사용 Claude skill(플러그인)입니다. 시험지(해설 포함)와 학생 손글씨 답안지 스캔, 반 명단을 주면 Claude가
부분 점수 기준(루브릭)을 만들고, 손글씨를 읽어 채점한 뒤 **빨간 글씨 채점 답안지 PDF**와 **엑셀 점수표**를 만들어 줍니다.
프로그램을 따로 받지 않고 **Claude 데스크톱 앱의 Code 탭** 안에서 쓰며, 한 번 설치하면 새 버전이 저절로 들어옵니다.

AI 채점은 초안입니다. 점수 뒤에 `?`가 붙은 곳(확인이 필요한 곳)을 강사가 보고 말로 고치면 최종본이 됩니다.

**자세한 사용법은 [강사용 안내](docs/안내/index.html)** (설치 버튼, 폴더에 넣을 것, 채점 순서, 말로 고치기, 문제 해결).

## 설치 (처음 한 번)

필요한 것: Claude **유료 요금제**(Pro·Max·Team 등), Claude 데스크톱 앱, Windows는 [Git for Windows](https://git-scm.com/downloads/win).
앱의 **Code** 탭(세션은 Local)에서 차례로 붙여 넣습니다. *(Windows에서 아직 확인하지 않은 단계입니다)*

```
/plugin marketplace add https://github.com/Dawon-edu/dawoni-skill.git
```

```
/plugin install dawoni@dawoni-skill
```

그다음 `/plugin` → **Marketplaces** → **dawoni-skill** → **auto-update**를 켜고(처음엔 꺼져 있습니다) 앱을 껐다 켭니다.
채점 도구(uv)는 처음 채점할 때 Claude가 설치하겠다고 묻습니다 — 허용을 누르면 됩니다.
손글씨는 Fable이 읽고 채점은 Sonnet이 하도록 다워니가 알아서 나눕니다 — 대화는 Sonnet으로 두셔도 됩니다(자세한 것은 [SKILL.md](skills/dawoni/SKILL.md) 0절, 가장 작은 모델 Haiku는 쓰지 않음). 반이 여럿이면 나머지를 한꺼번에 시작하기 전에 사용량 배수를 알려 줍니다.

## 쓰기

Code 탭에서 채점용 폴더를 고르고 이렇게 말합니다(시험지·**빈 답안지**·반별 스캔 PDF·반 명단을 미리 넣어 두어도 Claude가 정리합니다).

> 채점해 줘

Claude가 묻는 것에 답하면 폴더에 `채점 답안지/`(반별 PDF)와 `<시험 이름>.xlsx`가 생깁니다. 고칠 곳은 말로 하면 됩니다
("1반 김하나 3번 (1) 4점으로", "남은 것은 다 그대로 해 줘"). 직접 부르려면 `/dawoni:dawoni`.

## 업데이트

자동 업데이트를 켜 두면 다음에 앱을 켤 때 새 판이 적용됩니다. 바로 받으려면 `/plugin marketplace update dawoni-skill` 후 앱을 다시 켭니다.

## 알아 둘 것

- 학생 답안과 명단은 내 PC의 폴더에 있고, 채점을 위해 Claude(Anthropic)로 보내집니다. 이 저장소(GitHub)로는 아무것도 올라가지 않습니다.
- 손글씨 이름은 반 명단이 있어야 잘 맞고, 옅은 스캔은 읽지 못합니다 — 진하게 스캔하세요.
- 그래프·작도 답안은 실제 답안으로 확인해 보지 못했습니다. `?` 표시를 꼭 보세요.
- 상태: 채점 전 과정(루브릭 → 판독 → 채점 → PDF·엑셀)이 맥에서 실제 시험 자료로 돌아가는 것을 확인했습니다.
  **Windows 설치·실행은 아직 실측 전**입니다([점검표](docs/Windows_실측.md)).

## 만드는 사람에게

개발 안내는 [CLAUDE.md](CLAUDE.md), 개발 계획과 진행 기록은 [docs/개발_계획.md](docs/개발_계획.md), 배포·업데이트에 대해 확인한 사실은
[docs/배포_확인.md](docs/배포_확인.md), 가짜 시험 폴더 도구는 `tools/make_fake_exam.py`(AI 없이 끝까지 돌려 보기는 `tools/fake_fill.py`).
이 저장소는 공개입니다 — 실제 학생·시험 자료를 넣지 않습니다.

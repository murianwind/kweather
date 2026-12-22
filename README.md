# 케이웨더 생활지수 Sensor

![HAKC][hakc-shield] ![Version][version-shield]

케이웨더 생활지수(K-Weather Living Jisu) Sensor 입니다.<br>
- 검은별31님께서 쓰셨던 카페글(<https://cafe.naver.com/koreassistant/809>)을 보고 센서로 만들어 봤습니다.
- 케이웨더 생활지수에서 제공되는 나들이, 빨래, 세차, 불조심, 운동, 공해, 부패, 자외선, 냉방, 난방, 불쾌, 감기지수 센서를 생성합니다.
- miumida님이 만든 [kweather](https://github.com/miumida/kweather)를 이어받아 관리하는 저장소입니다.

![screenshot_1](img/Screenshot_1.png)<br>
![screenshot_2](img/Screenshot_2.png)<br>

통합구성요소 적용<br>
![integrations_01](img/integrations_01.png)<br>
![integrations_02](img/integrations_02.png)<br>
<br><br>
## Version history
| Version | Date        | 내용            |
| :-----: | :---------: | ------------- |
| v1.0.0    | 2020.03.03  | First version  |
| v1.0.1    | 2020.03.04  | 공해지수 MDI 아이콘 변경  |
| v1.0.2    | 2020.09.21  | 불쾌지수 MDI 아이콘 변경  |
| v1.1.0    | 2020.10.28  | 통합구성요소 적용  |
| v1.1.1    | 2020.11.10  | 통합구성요소 기기증가 오류 수정   |
| v1.1.2    | 2020.11.26  | 통합구성요소 문구 수정   |
| v1.1.3    | 2020.12.14  | 버전체계 변경에 따른 수정   |
| v1.1.4    | 2021.03.05  | manifest.json 파일 version 정보 추가  |
| v1.2.0    | 2021.04.08  | 통합구성요소 로직 수정 |
| v1.2.1    | 2021.12.15  | Fixed bug |
| v1.3.0    | 2022.09.24  | Renewal |
| v1.3.1    | 2023.07.20  | DeviceEntryType -> entry_type |
| v1.3.2    | 2023.07.29  | DeviceEntryType 원복 |
| v1.3.4    | 2025.06.17  | Fixed bug |

<br><br>
## Installation
### Manual
- 이 저장소의 `custom_components/kweather` 폴더 전체를 HA 설정 폴더 아래로 복사합니다.<br>
  복사한 뒤 위치는 `<config directory>/custom_components/kweather/` 입니다. 폴더 안의 파일과 하위 폴더(번역 등)를 모두 넣어야 통합이 로드되고 화면에서 추가할 수 있습니다.<br>
- Home-Assistant 를 재시작합니다<br>
- 아래 Usage대로 통합구성요소 화면에서 추가합니다. configuration.yaml 설정은 지원하지 않습니다.<br>
### HACS
- HACS 화면 오른쪽 위 메뉴(⋮) > 사용자 지정 저장소(Custom repositories)를 선택합니다.
- 저장소에 `https://github.com/murianwind/kweather` 를 넣고 유형(Type)은 `Integration`을 골라 추가합니다.
- HACS에서 `[KR] K-Weather 생활지수`를 검색해 내려받고 Home-Assistant 를 재시작합니다.

<br><br>
## Usage
### Custom Integration
- 설정 > 기기 및 서비스 > 통합구성요소 추가하기 > `K-Weather 생활지수` 선택 > 지역을 고른 뒤 확인합니다.
- 지역은 하나만 설정할 수 있습니다. 다른 지역으로 바꾸려면 통합구성요소를 삭제하고 다시 추가합니다.
- 생활지수는 한 시간마다 다시 받습니다.
- Home-Assistant 를 시작할 때 케이웨더 서버에 연결하지 못하면 통합구성요소가 '다시 시도 중'으로 보이고, 연결되면 센서가 저절로 만들어집니다.
<br><br>
### 지역
- 설정 화면의 목록에서 아래 지역 중 하나를 고릅니다.

|번호|지역|
|--|-------|
|01|서울/경기|
|02|강원영서 |
|03|강원영동 |
|04|충청북도 |
|05|충청남도 |
|06|경상북도 |
|07|경상남도 |
|08|전라북도 |
|09|전라남도 |
|10|제주도|

<br><br>
### 생활지수
- 아래 표의 항목들이 지수센서로 등록됩니다. 엔티티 ID는 `sensor.kweather_<코드 소문자>` 입니다(예: `sensor.kweather_carwash`).
- 센서 이름은 `<항목>지수`(예: 세차지수)이고, 화면에는 기기 이름을 앞에 붙인 `K-Weather 생활지수 세차지수`처럼 보입니다.
- 빨래 코드는 원래 철자인 `lundary`를 그대로 씁니다. 이미 만든 자동화와 대시보드가 깨지지 않도록 엔티티 ID도 `sensor.kweather_lundary`로 유지합니다.

|코드|항목|
|--------|------|
|picnic   |나들이|
|lundary  |빨래| 
|carWash  |세차| 
|fire     |불조심|
|fitness |운동|
|pollution|공해| 
|spoilage|부패| 
|uv       |자외선|
|cold  |냉방| 
|heat  |난방| 
|discomfort     |불쾌| 
|influ     |감기| 

- 센서 상태는 지수 값입니다. 속성에는 케이웨더가 준 `Name`(항목 이름), `Factor`(지수 값), `Discription`(설명, 원래 철자 그대로)과 마지막으로 받은 시각 `syncdate`가 들어갑니다. 값이 없으면 `-`로 보입니다.
- 센서 12개는 `K-Weather 생활지수` 기기 하나에 묶입니다. 기기 화면에서 기기를 삭제할 수 있고, 통합구성요소를 다시 불러오면 다시 만들어집니다.

<br><br>
## Lovelace
- button card를 통해서 조금 더 이쁘게 꾸며볼 수 있다.
- 몽쉘좋아님의 "버튼카드 + 케이웨더 생활지수" 카페 게시글(<https://cafe.naver.com/koreassistant/848>)
- 상큼한레몬님의 "케이웨더 생활지수 디자인 고민... (+ 디자인 추가)" 카페 게시글(<https://cafe.naver.com/koreassistant/853>)

<br><br>
## 참조 링크
[1] 검은별31님의 우리나라 환경에 맞는 세차센서 사용하기(<https://cafe.naver.com/koreassistant/809>)<br>
[2] 케이웨더 생활지수(<https://www.kweather.co.kr/forecast/forecast_living_jisu.html>)

<br>

#### Thanks your support!
<a href="https://www.buymeacoffee.com/miumida" target="_blank"><img src="https://www.buymeacoffee.com/assets/img/custom_images/white_img.png" alt="Buy Me A Coffee"></a>


[version-shield]: https://img.shields.io/badge/dynamic/json?label=version&color=orange&url=https%3A%2F%2Fraw.githubusercontent.com%2Fmurianwind%2Fkweather%2Fmaster%2Fcustom_components%2Fkweather%2Fmanifest.json&query=%24.version
[hakc-shield]: https://img.shields.io/badge/HAKC-Enjoy-blue.svg

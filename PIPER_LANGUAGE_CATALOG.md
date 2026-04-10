# Piper Sprachkatalog

Stand: 2026-04-10

Diese Liste basiert auf dem offiziellen Piper-Katalog `voices.json` und fuehrt
alle aktuell verfuegbaren Sprachcodes mit Klartextnamen und
Qualitaetsstufen auf.

## Quellen

- Offizieller Voices-Katalog:
  `https://huggingface.co/rhasspy/piper-voices/raw/main/voices.json`
- Offizielle Sprachuebersicht:
  `https://github.com/rhasspy/piper/blob/master/VOICES.md`
- Vergleich mit Client:
  [PIPER_CLIENT_LANGUAGE_COMPARISON.md](PIPER_CLIENT_LANGUAGE_COMPARISON.md)

## Qualitaetsstufen

- `high`: groesste bzw. hochwertigste offizielle Modellklasse
- `medium`: Standardklasse, im Katalog am haeufigsten vorhanden
- `low`: kompakter als `medium`
- `x_low`: kleinste offizielle Modellklasse

## Uebersicht

- Offizieller Piper-Katalog: 158 Voices
- Offizielle Sprachcodes: 49
- Verteilung der Qualitaetslabels:
  `high=10`, `medium=109`, `low=26`, `x_low=13`
- Tatsaechlich lokal vorhanden in `./docker/piper/voices`:
  158 `.onnx`-Voices in 49 Sprachcodes
- Lokales Pflicht-Manifest in diesem Repo: 157 aufloesbare Voices
- Abweichung im Pflicht-Manifest:
  `no_NO-nvcc-medium` ist upstream gelistet, liefert derzeit aber `404`
- Zusaetzliche lokale Voice ausserhalb des offiziellen Katalogs:
  `tr_TR-fahrettin-medium`

## Sprachliste

| Sprachcode | Sprache | Land/Region | Verfuegbare Qualitaeten | Offizielle Voices | Lokaler Stand |
|---|---|---|---|---|---|
| `ar_JO` | Arabisch | Jordanien | `medium, low` | `ar_JO-kareem-low`, `ar_JO-kareem-medium` | vollstaendig: `2/2 offiziell` |
| `bg_BG` | Bulgarisch | Bulgarien | `medium` | `bg_BG-dimitar-medium` | vollstaendig: `1/1 offiziell` |
| `ca_ES` | Katalanisch | Spanien | `medium, x_low` | `ca_ES-upc_ona-medium`, `ca_ES-upc_ona-x_low`, `ca_ES-upc_pau-x_low` | vollstaendig: `3/3 offiziell` |
| `cs_CZ` | Tschechisch | Tschechien | `medium, low` | `cs_CZ-jirka-low`, `cs_CZ-jirka-medium` | vollstaendig: `2/2 offiziell` |
| `cy_GB` | Walisisch | Grossbritannien | `medium` | `cy_GB-bu_tts-medium`, `cy_GB-gwryw_gogleddol-medium` | vollstaendig: `2/2 offiziell` |
| `da_DK` | Daenisch | Daenemark | `medium` | `da_DK-talesyntese-medium` | vollstaendig: `1/1 offiziell` |
| `de_DE` | Deutsch | Deutschland | `high, medium, low, x_low` | `de_DE-eva_k-x_low`, `de_DE-karlsson-low`, `de_DE-kerstin-low`, `de_DE-mls-medium`, `de_DE-pavoque-low`, `de_DE-ramona-low`, `de_DE-thorsten-high`, `de_DE-thorsten-low`, `de_DE-thorsten-medium`, `de_DE-thorsten_emotional-medium` | vollstaendig: `10/10 offiziell` |
| `el_GR` | Griechisch | Griechenland | `medium, low` | `el_GR-rapunzelina-low`, `el_GR-rapunzelina-medium` | vollstaendig: `2/2 offiziell` |
| `en_GB` | Englisch | Grossbritannien | `high, medium, low` | `en_GB-alan-low`, `en_GB-alan-medium`, `en_GB-alba-medium`, `en_GB-aru-medium`, `en_GB-cori-high`, `en_GB-cori-medium`, `en_GB-jenny_dioco-medium`, `en_GB-northern_english_male-medium`, `en_GB-semaine-medium`, `en_GB-southern_english_female-low`, `en_GB-vctk-medium` | vollstaendig: `11/11 offiziell` |
| `en_US` | Englisch | Vereinigte Staaten | `high, medium, low` | `en_US-amy-low`, `en_US-amy-medium`, `en_US-arctic-medium`, `en_US-bryce-medium`, `en_US-danny-low`, `en_US-hfc_female-medium`, `en_US-hfc_male-medium`, `en_US-joe-medium`, `en_US-john-medium`, `en_US-kathleen-low`, `en_US-kristin-medium`, `en_US-kusal-medium`, `en_US-l2arctic-medium`, `en_US-lessac-high`, `en_US-lessac-low`, `en_US-lessac-medium`, `en_US-libritts-high`, `en_US-libritts_r-medium`, `en_US-ljspeech-high`, `en_US-ljspeech-medium`, `en_US-norman-medium`, `en_US-reza_ibrahim-medium`, `en_US-ryan-high`, `en_US-ryan-low`, `en_US-ryan-medium`, `en_US-sam-medium` | vollstaendig: `26/26 offiziell` |
| `es_AR` | Spanisch | Argentinien | `high` | `es_AR-daniela-high` | vollstaendig: `1/1 offiziell` |
| `es_ES` | Spanisch | Spanien | `medium, low, x_low` | `es_ES-carlfm-x_low`, `es_ES-davefx-medium`, `es_ES-mls_10246-low`, `es_ES-mls_9972-low`, `es_ES-sharvard-medium` | vollstaendig: `5/5 offiziell` |
| `es_MX` | Spanisch | Mexiko | `high, medium` | `es_MX-ald-medium`, `es_MX-claude-high` | vollstaendig: `2/2 offiziell` |
| `eu_ES` | Baskisch | Spanien | `medium` | `eu_ES-antton-medium`, `eu_ES-maider-medium` | vollstaendig: `2/2 offiziell` |
| `fa_IR` | Farsi | Iran | `medium` | `fa_IR-amir-medium`, `fa_IR-ganji-medium`, `fa_IR-ganji_adabi-medium`, `fa_IR-gyro-medium`, `fa_IR-reza_ibrahim-medium` | vollstaendig: `5/5 offiziell` |
| `fi_FI` | Finnisch | Finnland | `medium, low` | `fi_FI-harri-low`, `fi_FI-harri-medium` | vollstaendig: `2/2 offiziell` |
| `fr_FR` | Franzoesisch | Frankreich | `medium, low` | `fr_FR-gilles-low`, `fr_FR-mls-medium`, `fr_FR-mls_1840-low`, `fr_FR-siwis-low`, `fr_FR-siwis-medium`, `fr_FR-tom-medium`, `fr_FR-upmc-medium` | vollstaendig: `7/7 offiziell` |
| `hi_IN` | Hindi | Indien | `medium` | `hi_IN-pratham-medium`, `hi_IN-priyamvada-medium`, `hi_IN-rohan-medium` | vollstaendig: `3/3 offiziell` |
| `hu_HU` | Ungarisch | Ungarn | `medium` | `hu_HU-anna-medium`, `hu_HU-berta-medium`, `hu_HU-imre-medium` | vollstaendig: `3/3 offiziell` |
| `id_ID` | Indonesisch | Indonesien | `medium` | `id_ID-news_tts-medium` | vollstaendig: `1/1 offiziell` |
| `is_IS` | Islaendisch | Island | `medium` | `is_IS-bui-medium`, `is_IS-salka-medium`, `is_IS-steinn-medium`, `is_IS-ugla-medium` | vollstaendig: `4/4 offiziell` |
| `it_IT` | Italienisch | Italien | `medium, x_low` | `it_IT-paola-medium`, `it_IT-riccardo-x_low` | vollstaendig: `2/2 offiziell` |
| `ka_GE` | Georgisch | Georgien | `medium` | `ka_GE-natia-medium` | vollstaendig: `1/1 offiziell` |
| `kk_KZ` | Kasachisch | Kasachstan | `high, x_low` | `kk_KZ-iseke-x_low`, `kk_KZ-issai-high`, `kk_KZ-raya-x_low` | vollstaendig: `3/3 offiziell` |
| `ku_TR` | Kurmandschi-Kurdisch | Tuerkei | `medium` | `ku_TR-berfin_renas-medium` | vollstaendig: `1/1 offiziell` |
| `lb_LU` | Luxemburgisch | Luxemburg | `medium` | `lb_LU-marylux-medium` | vollstaendig: `1/1 offiziell` |
| `lv_LV` | Lettisch | Lettland | `medium` | `lv_LV-aivars-medium` | vollstaendig: `1/1 offiziell` |
| `ml_IN` | Malayalam | Indien | `medium` | `ml_IN-arjun-medium`, `ml_IN-meera-medium` | vollstaendig: `2/2 offiziell` |
| `ne_NP` | Nepalesisch | Nepal | `medium, x_low` | `ne_NP-chitwan-medium`, `ne_NP-google-medium`, `ne_NP-google-x_low` | vollstaendig: `3/3 offiziell` |
| `nl_BE` | Niederlaendisch | Belgien | `medium, x_low` | `nl_BE-nathalie-medium`, `nl_BE-nathalie-x_low`, `nl_BE-rdh-medium`, `nl_BE-rdh-x_low` | vollstaendig: `4/4 offiziell` |
| `nl_NL` | Niederlaendisch | Niederlande | `medium, low` | `nl_NL-alex-medium`, `nl_NL-mls-medium`, `nl_NL-mls_5809-low`, `nl_NL-mls_7432-low`, `nl_NL-pim-medium`, `nl_NL-ronnie-medium` | vollstaendig: `6/6 offiziell` |
| `no_NO` | Norwegisch | Norwegen | `medium` | `no_NO-nvcc-medium`, `no_NO-talesyntese-medium` | abweichend: `1/2 offiziell`, fehlt lokal `no_NO-nvcc-medium` |
| `pl_PL` | Polnisch | Polen | `high, medium, low` | `pl_PL-bass-high`, `pl_PL-darkman-medium`, `pl_PL-gosia-medium`, `pl_PL-mc_speech-medium`, `pl_PL-mls_6892-low` | vollstaendig: `5/5 offiziell` |
| `pt_BR` | Portugiesisch | Brasilien | `medium, low` | `pt_BR-cadu-medium`, `pt_BR-edresson-low`, `pt_BR-faber-medium`, `pt_BR-jeff-medium` | vollstaendig: `4/4 offiziell` |
| `pt_PT` | Portugiesisch | Portugal | `medium` | `pt_PT-tugão-medium` | vollstaendig: `1/1 offiziell` |
| `ro_RO` | Rumaenisch | Rumaenien | `medium` | `ro_RO-mihai-medium` | vollstaendig: `1/1 offiziell` |
| `ru_RU` | Russisch | Russland | `medium` | `ru_RU-denis-medium`, `ru_RU-dmitri-medium`, `ru_RU-irina-medium`, `ru_RU-ruslan-medium` | vollstaendig: `4/4 offiziell` |
| `sk_SK` | Slowakisch | Slowakei | `medium` | `sk_SK-lili-medium` | vollstaendig: `1/1 offiziell` |
| `sl_SI` | Slowenisch | Slowenien | `medium` | `sl_SI-artur-medium` | vollstaendig: `1/1 offiziell` |
| `sq_AL` | Albanisch | Albanien | `medium` | `sq_AL-edon-medium` | vollstaendig: `1/1 offiziell` |
| `sr_RS` | Serbisch | Serbien | `medium` | `sr_RS-serbski_institut-medium` | vollstaendig: `1/1 offiziell` |
| `sv_SE` | Schwedisch | Schweden | `medium` | `sv_SE-alma-medium`, `sv_SE-lisa-medium`, `sv_SE-nst-medium` | vollstaendig: `3/3 offiziell` |
| `sw_CD` | Suaheli | Demokratische Republik Kongo | `medium` | `sw_CD-lanfrica-medium` | vollstaendig: `1/1 offiziell` |
| `te_IN` | Telugu | Indien | `medium` | `te_IN-maya-medium`, `te_IN-padmavathi-medium`, `te_IN-venkatesh-medium` | vollstaendig: `3/3 offiziell` |
| `tr_TR` | Tuerkisch | Tuerkei | `medium` | `tr_TR-dfki-medium` | abweichend: `1/1 offiziell` plus lokal `tr_TR-fahrettin-medium` |
| `uk_UA` | Ukrainisch | Ukraine | `medium, x_low` | `uk_UA-lada-x_low`, `uk_UA-ukrainian_tts-medium` | vollstaendig: `2/2 offiziell` |
| `ur_PK` | Urdu | Pakistan | `medium` | `ur_PK-fasih-medium` | vollstaendig: `1/1 offiziell` |
| `vi_VN` | Vietnamesisch | Vietnam | `medium, low, x_low` | `vi_VN-25hours_single-low`, `vi_VN-vais1000-medium`, `vi_VN-vivos-x_low` | vollstaendig: `3/3 offiziell` |
| `zh_CN` | Chinesisch | China | `medium, x_low` | `zh_CN-chaowen-medium`, `zh_CN-huayan-medium`, `zh_CN-huayan-x_low`, `zh_CN-xiao_ya-medium` | vollstaendig: `4/4 offiziell` |

## Sicht nach Qualitaetsstufen

### `high`

- Offiziell: 10 Voices
- Lokal vorhanden: 10 offizielle Voices
- Fehlend lokal: keine
- Voices:
  `de_DE-thorsten-high`, `en_GB-cori-high`, `en_US-lessac-high`, `en_US-libritts-high`, `en_US-ljspeech-high`, `en_US-ryan-high`, `es_AR-daniela-high`, `es_MX-claude-high`, `kk_KZ-issai-high`, `pl_PL-bass-high`

### `medium`

- Offiziell: 109 Voices
- Lokal vorhanden: 108 offizielle Voices
- Fehlend lokal:
  `no_NO-nvcc-medium`
- Zusaetzlich lokal ausserhalb des offiziellen Katalogs:
  `tr_TR-fahrettin-medium`
- Offizielle Voices:
  `ar_JO-kareem-medium`, `bg_BG-dimitar-medium`, `ca_ES-upc_ona-medium`, `cs_CZ-jirka-medium`, `cy_GB-bu_tts-medium`, `cy_GB-gwryw_gogleddol-medium`, `da_DK-talesyntese-medium`, `de_DE-mls-medium`, `de_DE-thorsten-medium`, `de_DE-thorsten_emotional-medium`, `el_GR-rapunzelina-medium`, `en_GB-alan-medium`, `en_GB-alba-medium`, `en_GB-aru-medium`, `en_GB-cori-medium`, `en_GB-jenny_dioco-medium`, `en_GB-northern_english_male-medium`, `en_GB-semaine-medium`, `en_GB-vctk-medium`, `en_US-amy-medium`, `en_US-arctic-medium`, `en_US-bryce-medium`, `en_US-hfc_female-medium`, `en_US-hfc_male-medium`, `en_US-joe-medium`, `en_US-john-medium`, `en_US-kristin-medium`, `en_US-kusal-medium`, `en_US-l2arctic-medium`, `en_US-lessac-medium`, `en_US-libritts_r-medium`, `en_US-ljspeech-medium`, `en_US-norman-medium`, `en_US-reza_ibrahim-medium`, `en_US-ryan-medium`, `en_US-sam-medium`, `es_ES-davefx-medium`, `es_ES-sharvard-medium`, `es_MX-ald-medium`, `eu_ES-antton-medium`, `eu_ES-maider-medium`, `fa_IR-amir-medium`, `fa_IR-ganji-medium`, `fa_IR-ganji_adabi-medium`, `fa_IR-gyro-medium`, `fa_IR-reza_ibrahim-medium`, `fi_FI-harri-medium`, `fr_FR-mls-medium`, `fr_FR-siwis-medium`, `fr_FR-tom-medium`, `fr_FR-upmc-medium`, `hi_IN-pratham-medium`, `hi_IN-priyamvada-medium`, `hi_IN-rohan-medium`, `hu_HU-anna-medium`, `hu_HU-berta-medium`, `hu_HU-imre-medium`, `id_ID-news_tts-medium`, `is_IS-bui-medium`, `is_IS-salka-medium`, `is_IS-steinn-medium`, `is_IS-ugla-medium`, `it_IT-paola-medium`, `ka_GE-natia-medium`, `ku_TR-berfin_renas-medium`, `lb_LU-marylux-medium`, `lv_LV-aivars-medium`, `ml_IN-arjun-medium`, `ml_IN-meera-medium`, `ne_NP-chitwan-medium`, `ne_NP-google-medium`, `nl_BE-nathalie-medium`, `nl_BE-rdh-medium`, `nl_NL-alex-medium`, `nl_NL-mls-medium`, `nl_NL-pim-medium`, `nl_NL-ronnie-medium`, `no_NO-nvcc-medium`, `no_NO-talesyntese-medium`, `pl_PL-darkman-medium`, `pl_PL-gosia-medium`, `pl_PL-mc_speech-medium`, `pt_BR-cadu-medium`, `pt_BR-faber-medium`, `pt_BR-jeff-medium`, `pt_PT-tugão-medium`, `ro_RO-mihai-medium`, `ru_RU-denis-medium`, `ru_RU-dmitri-medium`, `ru_RU-irina-medium`, `ru_RU-ruslan-medium`, `sk_SK-lili-medium`, `sl_SI-artur-medium`, `sq_AL-edon-medium`, `sr_RS-serbski_institut-medium`, `sv_SE-alma-medium`, `sv_SE-lisa-medium`, `sv_SE-nst-medium`, `sw_CD-lanfrica-medium`, `te_IN-maya-medium`, `te_IN-padmavathi-medium`, `te_IN-venkatesh-medium`, `tr_TR-dfki-medium`, `uk_UA-ukrainian_tts-medium`, `ur_PK-fasih-medium`, `vi_VN-vais1000-medium`, `zh_CN-chaowen-medium`, `zh_CN-huayan-medium`, `zh_CN-xiao_ya-medium`

### `low`

- Offiziell: 26 Voices
- Lokal vorhanden: 26 offizielle Voices
- Fehlend lokal: keine
- Voices:
  `ar_JO-kareem-low`, `cs_CZ-jirka-low`, `de_DE-karlsson-low`, `de_DE-kerstin-low`, `de_DE-pavoque-low`, `de_DE-ramona-low`, `de_DE-thorsten-low`, `el_GR-rapunzelina-low`, `en_GB-alan-low`, `en_GB-southern_english_female-low`, `en_US-amy-low`, `en_US-danny-low`, `en_US-kathleen-low`, `en_US-lessac-low`, `en_US-ryan-low`, `es_ES-mls_10246-low`, `es_ES-mls_9972-low`, `fi_FI-harri-low`, `fr_FR-gilles-low`, `fr_FR-mls_1840-low`, `fr_FR-siwis-low`, `nl_NL-mls_5809-low`, `nl_NL-mls_7432-low`, `pl_PL-mls_6892-low`, `pt_BR-edresson-low`, `vi_VN-25hours_single-low`

### `x_low`

- Offiziell: 13 Voices
- Lokal vorhanden: 13 offizielle Voices
- Fehlend lokal: keine
- Voices:
  `ca_ES-upc_ona-x_low`, `ca_ES-upc_pau-x_low`, `de_DE-eva_k-x_low`, `es_ES-carlfm-x_low`, `it_IT-riccardo-x_low`, `kk_KZ-iseke-x_low`, `kk_KZ-raya-x_low`, `ne_NP-google-x_low`, `nl_BE-nathalie-x_low`, `nl_BE-rdh-x_low`, `uk_UA-lada-x_low`, `vi_VN-vivos-x_low`, `zh_CN-huayan-x_low`

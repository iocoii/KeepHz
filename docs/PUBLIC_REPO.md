# Come si genera la copia pubblica

`dist/keephz-public/` è un repo git **separato** (senza remote) pronto per GitHub.
Non è tracciato qui: `dist/` è in `.gitignore`. Questo documento è la ricetta, così la
copia si può rigenerare identica dopo nuovi commit.

## Ricetta

```bash
./scripts/export-public.sh dist/keephz-public     # destinazione di default se manca l'argomento
```

Lo script lavora per **allowlist**: copia solo i file e le directory elencati al suo interno,
quindi una nuova cartella di lavoro non finisce online per distrazione. Crea un repository con
**un solo commit** (nessuna storia ereditata, nessun vecchio autore o hostname), esclude i dump
del dispositivo, i binari vendor e i derivati GPL, e si ferma se nella copia resta un riferimento
personale, un file oltre 5 MB o un binario che dovrebbe essere compilato.

L'identità pubblica è `KeepHz contributors <keephz@users.noreply.github.com>`. Lo script copia
HEAD in `dist/keephz-public`, rimuove le voci interne dell'allowlist (dump, derivati GPL,
`docs/internal/`, ecc.), aggiunge `tools/*.jar` al `.gitignore` e crea un commit nuovo con
quell'identità. Licenza, avvisi e `.gitattributes` sono già nel repo principale.

## Perché queste scelte

- **scrcpy fuori dal repo**: `scrcpy-server-patched` è un derivato GPL. Toglierlo permette MIT
  per il nostro codice e toglie ogni dubbio di redistribuzione. Resta `scripts/patch_scrcpy.py`,
  che patcha un server fornito dall'utente.
- **jar fuori dal repo**: artefatto ricostruibile. La build è byte-ripetibile, quindi la Release
  può pubblicare un `sha256` che chiunque può riprodurre.
- **`snapshots/` fuori dall'allowlist**: i dump `dumpsys` sono materiale locale del dispositivo,
  non fanno parte della copia pubblica.
- **`docs/internal/`, i piani e le note di lavoro personali fuori**: descrivono il workspace
  privato, non il progetto pubblicato; restano in `local-notes/` (ignorata).

## Verifica

Lo script rifiuta l'export se trova un autore diverso dall'identità pubblica, un riferimento
personale (path di casa, `C:\Users`, hostname, email non pubbliche), un file oltre 5 MB o un
binario che dovrebbe essere compilato. I conteggi di file e dimensione della copia vengono
stampati a ogni esecuzione e rigenerati a ogni export, quindi non li ripetiamo qui.

Controlli di lavoro, eseguiti in questo repository prima del commit:

| Controllo | Esito |
|---|---|
| `python3 packaging/update-runtime-manifest.py --check` | formato del manifest OK (nessuna rete) |
| `./tests/mux/run.sh` | 16 controlli OK |
| `python3 -m pytest -q -rs tests/python` | **246 passed, 2 skipped** (gli skip richiedono FFmpeg e ffprobe); nella copia pubblica senza dump del dispositivo privati: **232 passed, 11 skipped** |
| `./scripts/build.sh` con JDK 21.0.2, android-35, build-tools 35.0.0 | `tools/keephz.jar` 44417 B, `sha256 4920a3487f3d50330bd9be28b2c02bdc587797255c8619a51ce2544f82a4a603` |

Dopo l'export, la copia si verifica compilando al suo interno e confrontando l'hash con
`tools/keephz.jar.sha256`; il jar ignorato deve lasciare `git status` pulito.

## Cosa manca prima del push

1. `git remote add origin …` e push: non fatto, nessuna autorizzazione nel workspace.
2. Un numero di versione e un tag `v*` per la prima Release pubblica.

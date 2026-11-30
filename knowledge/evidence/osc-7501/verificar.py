"""Observa quatro relatos OSC 7501 e a consulta posterior à saída do processo."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time


RELATOS = [
    {"state": "working", "app": "ficha", "progress": 20},
    {"state": "blocked", "app": "ficha", "kind": "permission"},
    {"state": "working", "app": "ficha"},
    {"state": "done", "app": "ficha"},
]


def emitir():
    for numero, relato in enumerate(RELATOS):
        campos = ":".join(f"{chave}={valor}" for chave, valor in relato.items())
        os.write(1, b"\x1b]7501;" + campos.encode("ascii") + b"\x1b\\")
        limite = time.monotonic() + 15
        while not Path(f"lido-{numero}").exists():
            if time.monotonic() >= limite:
                raise TimeoutError("O leitor não confirmou a observação.")
            time.sleep(0.025)


def verificar(pasta):
    hc = shutil.which("hc")
    if not hc:
        raise SystemExit("A verificação usa o executável hc do Herdr Core.")
    ambiente = {k: v for k, v in os.environ.items() if not k.startswith(("HC_", "HERDR_", "SHEPRD_"))}
    socket = pasta / "core.sock"
    ambiente.update(HC_SOCKET=str(socket), HC_SESSION="verificacao",
                    XDG_STATE_HOME=str(pasta / "estado"), XDG_CONFIG_HOME=str(pasta / "config"))

    def executar(*args, conferir=True):
        return subprocess.run([hc, *args], cwd=pasta, env=ambiente, capture_output=True,
                              text=True, timeout=10, check=conferir).stdout

    def observar(condicao):
        limite = time.monotonic() + 8
        while time.monotonic() < limite:
            terminal = json.loads(executar("get", "verificacao"))
            if condicao(terminal):
                return {"processo": terminal["state"], "relato": terminal.get("status"),
                        "codigo_de_saida": terminal.get("exit_code")}
            time.sleep(0.05)
        raise TimeoutError("O receptor não apresentou a transição esperada.")

    resultado = {"receptor": executar("--version").strip(), "relatos_em_vida": []}
    try:
        executar("run", "--bg", "--no-parent", "--no-notify", "--cwd", str(pasta),
                 "--name", "verificacao", "--", sys.executable, str(Path(__file__).resolve()), "--emitir")
        for numero, relato in enumerate(RELATOS):
            visto = observar(lambda t: t["state"] == "live" and t.get("status") == relato)
            resultado["relatos_em_vida"].append(visto)
            (pasta / f"lido-{numero}").touch()
        resultado["consulta_apos_saida"] = observar(lambda t: t["state"] == "finished")
        if resultado["consulta_apos_saida"]["codigo_de_saida"] != 0:
            raise RuntimeError("O emissor terminou com erro.")
        return resultado
    finally:
        if socket.is_socket():
            executar("kill", "verificacao", conferir=False)
            executar("rm", "verificacao", conferir=False)
            executar("server", "stop", conferir=False)


if __name__ == "__main__":
    if sys.argv[1:] == ["--emitir"]:
        emitir()
    else:
        with tempfile.TemporaryDirectory(prefix="bof-osc-", dir="/tmp") as diretorio:
            print(json.dumps(verificar(Path(diretorio)), ensure_ascii=False, indent=2))

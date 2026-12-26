#!/usr/bin/env python3
"""Distinct native Electron preview with legacy DUR + Genesis; no release upload."""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("legacy_studio_packaging", ROOT/"tools/studio/package.py")
LEGACY = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(LEGACY)
VERSION = "3.0.0-dev"
DISPLAY = "DUR Studio Genesis Preview"
BUNDLE_ID = "dev.durlang.studio.genesis.preview"
PLATFORMS = ("macOS-arm64","Windows-x64")
IR6 = "int combine(int a,int b){return (a & b) | (a ^ b);} int main(){return combine(5,3);}\n"
IR7 = "int shiftleft(int a,int b){return a << b;} int shiftright(int a,int b){return a >> b;} int main(){return shiftleft(3,3)+shiftright(-16,3);}\n"
LOGICAL = (ROOT/"examples/genesis/logical_demo.dur").read_text(encoding="utf-8")
BOOL = (ROOT/"examples/genesis/bool_demo.dur").read_text(encoding="utf-8")
TYPED = (ROOT/"examples/genesis/typed_demo.dur").read_text(encoding="utf-8")
TYPED_LAZY = (ROOT/"examples/genesis/typed_lazy_demo.dur").read_text(encoding="utf-8")
GENERIC_TWO = (ROOT/"studio/fixtures/generic-two.dur").read_text(encoding="utf-8")
GENERIC_MARKER = (ROOT/"studio/fixtures/generic-marker.dur").read_text(encoding="utf-8")
STATIC_TRAIT = (ROOT/"studio/fixtures/static-trait.dur").read_text(encoding="utf-8")
TWO_STATIC_METHODS = (ROOT/"studio/fixtures/two-static-methods.dur").read_text(encoding="utf-8")
OPTION_RESULT = (ROOT/"studio/fixtures/option-result.dur").read_text(encoding="utf-8")
KOTLIN_SOURCE = (ROOT/"studio/fixtures/scalar-kotlin.kt").read_text(encoding="utf-8")
CSHARP_SOURCE = (ROOT/"studio/fixtures/scalar-csharp.cs").read_text(encoding="utf-8")
SWIFT_SOURCE = (ROOT/"studio/fixtures/scalar-swift.swift").read_text(encoding="utf-8")
ZIG_SOURCE = (ROOT/"studio/fixtures/scalar-zig.zig").read_text(encoding="utf-8")
CPP_SOURCE = (ROOT/"studio/fixtures/scalar-cpp.cpp").read_text(encoding="utf-8")
WAT_SOURCE = (ROOT/"studio/fixtures/scalar-wat.wat").read_text(encoding="utf-8")
DPM_EXAMPLE = b"int test_arithmetic(){return 6*7-42;} int test_lazy(){if(false && 1/0>0){return 1;}else{return 0;}} int main(){return 42;}\n"
DPM_MANIFEST = b"DURPROJECT 1\nname studio-dpm-demo\nversion 0.1.0\nentry main.dur\n"
TYPED_DPM_EXAMPLE = b"bool flip(bool v){return !v;} int test_bool(){if(flip(false)){return 0;}else{return 1;}} int test_lazy(){if(false && 1/0>0){return 1;}else{return 0;}} int main(){return 42;}\n"
TYPED_DPM_MANIFEST = b"DURPROJECT 2\nname studio-typed-demo\nversion 0.1.0\nprofile typed\nentry main.dur\n"
TYPED_V3_MANIFEST = b"DURPROJECT 3\nname studio-typed-v3-demo\nversion 0.1.0\nprofile typed\nentry main.dur\nmodule alpha.dur\nmodule beta.dur\n"
TYPED_V3_FILES = {"main.dur": b"int main(){return answer();}\n", "alpha.dur": b"int answer(){return 42;}\n", "beta.dur": b"int test_ok(){return 0;}\n"}
EXPECTED_TARGETS = {"c":"int64_t", "rust":"fn ", "python":"def ", "go":"package main"}
SHA = re.compile(r"[0-9a-f]{40}")


def require(ok, text):
    if not ok:
        raise ValueError(text)


def run(argv, *, timeout=30, **kwargs):
    return subprocess.run([str(x) for x in argv], check=True, timeout=timeout, **kwargs)


def sha(path):
    return LEGACY.sha256(path)


def suffix(win):
    return ".exe" if win else ""


def paths(folder,win):
    if win:
        return folder/(DISPLAY+".exe"),folder/"resources"
    contents=folder/(DISPLAY+".app")/"Contents"
    return contents/"MacOS"/DISPLAY, contents/"Resources"


def compiler_paths(resources,win):
    return tuple(resources/"compiler"/(name+suffix(win)) for name in ("dur","dur-genesis"))


def header(path,variant):
    """Check selected native executable architecture; smoke verifies behavior."""
    st=path.lstat()
    require(stat.S_ISREG(st.st_mode) and 64<=st.st_size<=128*1024*1024,"not a bounded regular executable")
    with path.open("rb") as f:
        start=f.read(64)
        if variant=="Windows-x64":
            require(start[:2]==b"MZ","not a PE executable")
            offset=struct.unpack_from("<I",start,60)[0]
            require(64<=offset<=st.st_size-26 and offset<=1024*1024,"invalid PE offset")
            f.seek(offset)
            h=f.read(26)
            require(h[:4]==b"PE\0\0" and struct.unpack_from("<H",h,4)[0]==0x8664
                    and struct.unpack_from("<H",h,22)[0]&2 and not struct.unpack_from("<H",h,22)[0]&0x2000
                    and struct.unpack_from("<H",h,24)[0]==0x20b,"not a Windows x64 PE32+ executable")
        else:
            require(variant=="macOS-arm64" and start[:4]==b"\xcf\xfa\xed\xfe"
                    and struct.unpack_from("<I",start,4)[0]==0x0100000c
                    and struct.unpack_from("<I",start,12)[0]==2,"not an ARM64 Mach-O executable")
            require(st.st_mode&0o111,"compiler is not executable")


def inject(resources,legacy,genesis,win):
    # Existing app copy strips test files/node_modules and rejects input symlinks.
    embedded=LEGACY.inject_studio(resources,legacy,win)
    _,second=compiler_paths(resources,win)
    require(not second.exists() and not second.is_symlink(),"unexpected bundled Genesis")
    shutil.copy2(genesis,second)
    if not win:
        second.chmod(0o755)
    app_manifest=resources/"app/package.json"
    app=json.loads(app_manifest.read_text(encoding="utf-8"))
    # Distinct profile/name: never use the installed historical Studio's data.
    app.update(name="dur-studio-genesis-preview",productName=DISPLAY,version=VERSION)
    app_manifest.write_text(json.dumps(app,indent=2)+"\n",encoding="utf-8")
    return embedded,second


def docs(folder,win):
    LEGACY.docs_and_example(folder,win)
    shutil.copy2(ROOT/"THIRD_PARTY_NOTICES.txt",folder/"THIRD_PARTY_NOTICES.txt")
    (folder/"example/ir6.dur").write_text(IR6,encoding="utf-8")
    (folder/"example/ir7.dur").write_text(IR7,encoding="utf-8")
    (folder/"example/logical.dur").write_text(LOGICAL,encoding="utf-8")
    (folder/"example/bool.dur").write_text(BOOL,encoding="utf-8")
    (folder/"example/typed.dur").write_text(TYPED,encoding="utf-8")
    (folder/"example/typed-lazy.dur").write_text(TYPED_LAZY,encoding="utf-8")
    (folder/"example/generic-two.dur").write_text(GENERIC_TWO,encoding="utf-8")
    (folder/"example/generic-marker.dur").write_text(GENERIC_MARKER,encoding="utf-8")
    (folder/"example/static-trait.dur").write_text(STATIC_TRAIT,encoding="utf-8")
    (folder/"example/two-static-methods.dur").write_text(TWO_STATIC_METHODS,encoding="utf-8")
    (folder/"example/option-result.dur").write_text(OPTION_RESULT,encoding="utf-8")
    (folder/"example/scalar-kotlin.kt").write_text(KOTLIN_SOURCE,encoding="utf-8")
    (folder/"example/scalar-csharp.cs").write_text(CSHARP_SOURCE,encoding="utf-8")
    (folder/"example/scalar-swift.swift").write_text(SWIFT_SOURCE,encoding="utf-8")
    (folder/"example/scalar-zig.zig").write_text(ZIG_SOURCE,encoding="utf-8")
    (folder/"example/scalar-cpp.cpp").write_text(CPP_SOURCE,encoding="utf-8")
    (folder/"example/scalar-wat.wat").write_text(WAT_SOURCE,encoding="utf-8")
    project=folder/"example/studio-dpm-demo"
    project.mkdir()
    (project/"dur.project").write_bytes(DPM_MANIFEST)
    (project/"main.dur").write_bytes(DPM_EXAMPLE)
    typed_project=folder/"example/studio-typed-demo"
    typed_project.mkdir()
    (typed_project/"dur.project").write_bytes(TYPED_DPM_MANIFEST)
    (typed_project/"main.dur").write_bytes(TYPED_DPM_EXAMPLE)
    typed_v3=folder/"example/studio-typed-v3-demo"
    typed_v3.mkdir()
    (typed_v3/"dur.project").write_bytes(TYPED_V3_MANIFEST)
    for name,data in TYPED_V3_FILES.items():
        (typed_v3/name).write_bytes(data)
    app=DISPLAY+(".exe" if win else ".app")
    (folder/"START-HERE.txt").write_text(
        f"{DISPLAY} {VERSION}\n\n"
        f"Распакуйте ZIP полностью и откройте {app}. "
        "Старый DUR Studio менять/удалять не нужно.\n"
        "Встроены два локальных компилятора: исторический dur (Run/Check) "
        "и экспериментальный dur-genesis (Live Morph).\n"
        "Откройте example/hello.dur и нажмите Run: 42.\n"
        "Откройте example/ir6.dur, example/ir7.dur, example/logical.dur или example/bool.dur, нажмите Live Morph и выберите C11, Rust, Python 3 или Go. "
        "Для example/typed.dur выберите Genesis IR8 Bool для запуска/проверки или профиль IR8 Bool в панели Live Morph и целевой язык. JavaScript/BigInt (Node ESM), TypeScript (.mts), C++17, Java (DurProgram.java) WebAssembly (.wat) Zig 0.14 (.zig) Kotlin/JVM (DurProgram.kt) C#/.NET (DurProgram.cs) и Swift 6 (DurProgram.swift) — только текстовый экспорт IR8; бинарный экспорт .wasm недоступен. JavaScript: импорт только ограниченных аннотированных JSDoc исходников .js/.mjs, не сгенерированного ESM или metadata; Java: импорт только одного public final class с public static long/boolean методами (не сгенерированный DurProgram.java и не metadata); TypeScript: импорт только явно типизированных bigint/boolean исходников .ts/.mts, не generated ESM или metadata; Kotlin: импорт только явно типизированных top-level fun Long/Boolean, val/var, .kt, без package/import, комментариев, generated Kotlin или metadata; импорт прочих новых языков недоступен. "
        "Кнопка «Пример · Generics ×2» открывает проверенный исходник из поставки без запуска; выберите явный Run, чтобы получить 42; IR8 показывает четыре независимые int/bool специализации. «Пример · Маркер» показывает пустые прямые scalar marker trait-ограничения; они проверяются при компиляции, не добавляют методы, стираются в IR8. «Пример · Static trait» показывает один явный pure static scalar-метод для int/bool, без динамического dispatch, объектов и default-методов. «Пример · Trait ×2» показывает два метода, явные int/bool реализации и ациклические межметодные вызовы; четыре конкретные функции в IR8. "
         "«Пример · Option / Result» открывает проверенный исходник локальных scalar int/bool сумм и исчерпывающего match; выберите явный Run (42). Нет ABI, вложенных/аффинных типов, передачи sum между функциями и общего ?-оператора; IR8 показывает скаляризованные теги и значения. "
        "Правая панель только для чтения; не запускает сгенерированный код. "
        "Панель IR8 / LLVM показывает канонический IR8 или LLVM для выбранной архитектуры, не машинный код и не доказательство корректности. Кнопка «Сохранить как…» создаёт новый .durir/.ll без перезаписи; исходник и редактор не меняются. В режиме DURIR 8 можно выбрать функцию и перейти к её терминальному диапазону только в текущем снимке редактора; это не трассировка и не карта нескольких файлов. "
        "Кнопка «Проверить формат» в Typed DPM читает сохранённые явно перечисленные файлы до lock, только оформление; не проверяет типы, не запускает и не изменяет файлы. Панель Typed Import принимает исходные C/Rust/Python/Go ограниченный аннотированный JavaScript примитивный Java, явный скалярный TypeScript и Kotlin Long/Boolean, или точный экспорт C/Rust/Python/Go с IR8 sidecar, показывает восстановленный DUR отдельно, не запускает и не перезаписывает код. "
        "IR6/IR7-пример не является гарантией поддержки старой кнопкой Run.\n"
        "Для реального запуска DPM-тестов выберите папку example/studio-dpm-demo в панели тестов и нажмите запуск. "
        "Выберите Legacy IR1–7 для studio-dpm-demo, или Typed IR8 и папку example/studio-typed-demo. Оба проекта имеют действующий dur.lock; тесты только читают сохранённый код. Ожидается 2/2. Также в Typed IR8 откройте example/studio-typed-v3-demo: «Проверить lock / состав» покажет три исходника и SHA-256, тесты 1/1. Проверка не меняет файлы. Кнопка «Просмотр» у исходника повторно сверяет весь lock и SHA-256 выбранного файла, показывает текст отдельно только для чтения; редактор не меняется.\n"
        "Это экспериментальный preview, не стабильный Genesis/DUROS. "
        "Нет Developer ID/нотаризации Apple или собственной подписи издателя Windows. "
        "Не отключайте защитные механизмы ОС.\n",
        encoding="utf-8")


def mac_bundle(runtime,stage,work):
    # Reuse pinned runtime layout, all framework symlinks and notices, then
    # rename the app and adjust identity before ad-hoc sealing.
    original=LEGACY.mac_bundle(runtime,stage,work)
    bundle=stage/(DISPLAY+".app")
    original.rename(bundle)
    info=bundle/"Contents/Info.plist"
    with info.open("rb") as f:
        p=plistlib.load(f)
    executable=bundle/"Contents/MacOS"/p["CFBundleExecutable"]
    executable.rename(executable.with_name(DISPLAY))
    p.update(CFBundleExecutable=DISPLAY,CFBundleName=DISPLAY,CFBundleDisplayName=DISPLAY,
             CFBundleIdentifier=BUNDLE_ID,CFBundleShortVersionString="3.0.0",CFBundleVersion="1")
    with info.open("wb") as f:
        plistlib.dump(p,f)
    return bundle


def mac_sign(bundle,embedded):
    first,second=embedded
    # Seal both independent native compilers before frameworks and outer app.
    run(["codesign","--force","--sign","-",second])
    LEGACY.mac_sign(bundle,first)


def verify_project_example(genesis,folder):
    project=folder/"example/studio-dpm-demo"
    require(project.is_dir() and sorted(p.name for p in project.iterdir())==["dur.lock","dur.project","main.dur"],"missing or extra DPM demo files")
    require((project/"dur.project").read_bytes()==DPM_MANIFEST and (project/"main.dur").read_bytes()==DPM_EXAMPLE,"DPM demo source changed")
    prior={p.name:p.read_bytes() for p in project.iterdir()}
    require(prior["dur.lock"].startswith(b"DURLOCK 1\n"),"DPM demo lock missing")
    result=json.loads(run([genesis,"project","test",project],capture_output=True).stdout)
    require(result.get("profile")=="genesis-project-test-v1" and result.get("status")=="passed" and result.get("passed")==2 and result.get("failed")==0 and [r["name"] for r in result["tests"]]==["test_arithmetic","test_lazy"],"DPM demo actual test mismatch")
    require(prior=={p.name:p.read_bytes() for p in project.iterdir()},"DPM demo changed during test")
    print("Bundled DPM project: 2/2 actual tests passed, no file mutation.",flush=True)
    project=folder/"example/studio-typed-demo"
    require(project.is_dir() and sorted(p.name for p in project.iterdir())==["dur.lock","dur.project","main.dur"],"missing or extra typed demo files")
    prior={p.name:p.read_bytes() for p in project.iterdir()}
    require(prior["dur.project"]==TYPED_DPM_MANIFEST and prior["main.dur"]==TYPED_DPM_EXAMPLE and prior["dur.lock"].startswith(b"DURLOCK 2\nprofile typed\n"),"typed DPM demo mismatch")
    result=json.loads(run([genesis,"typed","project","test",project],capture_output=True).stdout)
    require(result.get("profile")=="genesis-typed-project-test-v1" and result.get("status")=="passed" and result.get("passed")==2 and result.get("failed")==0 and [r["name"] for r in result["tests"]]==["test_bool","test_lazy"],"typed DPM demo actual test mismatch")
    require(prior=={p.name:p.read_bytes() for p in project.iterdir()},"typed DPM demo changed during test")
    print("Bundled typed DPM project: 2/2 actual tests passed, no file mutation.",flush=True)
    v3=folder/"example/studio-typed-v3-demo"
    require(v3.is_dir() and sorted(p.name for p in v3.iterdir())==sorted(["dur.project","dur.lock",*TYPED_V3_FILES]),"missing or extra typed v3 demo")
    prior={p.name:p.read_bytes() for p in v3.iterdir()}
    require(prior["dur.project"]==TYPED_V3_MANIFEST and all(prior[name]==data for name,data in TYPED_V3_FILES.items())
            and prior["dur.lock"].startswith(b"DURLOCK 3\nprofile typed\n"),"typed v3 demo mismatch")
    inventory=json.loads(run([genesis,"typed","project","inventory",v3],capture_output=True).stdout)
    digest=lambda value: hashlib.sha256(value).hexdigest()
    require(inventory.get("profile")=="genesis-typed-project-inventory-v1" and inventory.get("manifest_format")==3
            and inventory.get("lock_verified") is True
            and inventory.get("sources")==[{"file":name,"sha256":digest(data)} for name,data in TYPED_V3_FILES.items()]
            and inventory.get("manifest_sha256")==digest(prior["dur.project"])
            and inventory.get("lock_sha256")==digest(prior["dur.lock"])
            and inventory.get("ir_sha256")==prior["dur.lock"].decode("ascii").splitlines()[-1].removeprefix("ir "),
            "typed v3 inventory mismatch")
    report=json.loads(run([genesis,"typed","project","test",v3],capture_output=True).stdout)
    require(report.get("passed")==1 and report.get("failed")==0,"typed v3 tests mismatch")
    require(prior=={p.name:p.read_bytes() for p in v3.iterdir()},"typed v3 inventory/test mutated project")
    print("Bundled typed v3 project: actual locked inventory three ordered sources, test 1/1, no mutation.",flush=True)



def compiler_smoke(legacy,genesis,work):
    LEGACY.compiler_smoke(legacy,work)
    source=work/"bitwise preview.dur"
    source.write_text(IR6,encoding="utf-8")
    caps=json.loads(run([genesis,"capabilities"],capture_output=True).stdout)
    require("DURIR 6 i64-checked" in caps.get("formats",[]) and set(caps.get("export",[]))==set(EXPECTED_TARGETS),
            "Genesis binary lacks expected IR6/export capability")
    wire=run([genesis,"ir",source],capture_output=True).stdout
    require(wire.startswith(b"DURIR 6 i64-checked\n"),"IR6 compiler failed to produce canonical wire")
    result=json.loads(run([genesis,"run",source],capture_output=True).stdout)
    require(result.get("outcome")=="returned" and result.get("value")=="7","IR6 VM result mismatch")
    for language,needle in EXPECTED_TARGETS.items():
        out=run([genesis,"convert",source,"--to",language],capture_output=True).stdout
        require(b"combine" in out and needle.encode() in out,"IR6 conversion missing expected output")
    print("Bundled Genesis: IR6 wire + VM 7 + C/Rust/Python export",flush=True)
    shift=work/"checked shift preview.dur"
    shift.write_text(IR7,encoding="utf-8")
    wire=run([genesis,"ir",shift],capture_output=True).stdout
    require(wire.startswith(b"DURIR 7 i64-checked\n"),"IR7 wire missing")
    result=json.loads(run([genesis,"run",shift],capture_output=True).stdout)
    require(result.get("outcome")=="returned" and result.get("value")=="22","IR7 VM result mismatch")
    for language,needle in EXPECTED_TARGETS.items():
        out=run([genesis,"convert",shift,"--to",language],capture_output=True).stdout
        require(b"shiftleft" in out and needle.encode() in out,"IR7 conversion missing expected output")
    print("Bundled Genesis: IR7 wire + VM 22 + C/Rust/Python export",flush=True)


    logical=work/"logical preview.dur"
    logical.write_text(LOGICAL,encoding="utf-8")
    wire=run([genesis,"ir",logical],capture_output=True).stdout
    require(wire.startswith(b"DURIR 5 i64-checked\n"),"logical example canonical wire missing")
    result=json.loads(run([genesis,"run",logical],capture_output=True).stdout)
    require(result.get("outcome")=="returned" and result.get("value")=="42","logical short circuit VM mismatch")
    for language,needle in EXPECTED_TARGETS.items():
        out=run([genesis,"convert",logical,"--to",language],capture_output=True).stdout
        require(b"andguard" in out and needle.encode() in out,"logical conversion missing expected output")
    print("Bundled Genesis: logical example + VM 42 + C/Rust/Python export",flush=True)


    boolean=work/"boolean preview.dur"
    boolean.write_text(BOOL,encoding="utf-8")
    wire=run([genesis,"ir",boolean],capture_output=True).stdout
    require(wire.startswith(b"DURIR 5 i64-checked\n"),"Boolean example canonical wire missing")
    result=json.loads(run([genesis,"run",boolean],capture_output=True).stdout)
    require(result.get("outcome")=="returned" and result.get("value")=="42","Boolean short circuit VM mismatch")
    for language,needle in EXPECTED_TARGETS.items():
        out=run([genesis,"convert",boolean,"--to",language],capture_output=True).stdout
        require(b"choose" in out and needle.encode() in out,"Boolean conversion missing expected output")
    print("Bundled Genesis: Boolean example + VM 42 + C/Rust/Python export",flush=True)


    typed=work/"typed bool preview.dur"
    typed.write_text(TYPED,encoding="utf-8")
    wire=run([genesis,"typed","ir",typed],capture_output=True).stdout
    require(wire.startswith(b"DURIR 8 i64-bool-checked\n"),"typed IR8 wire missing")
    result=json.loads(run([genesis,"typed","run",typed],capture_output=True).stdout)
    require(result.get("outcome")=="returned" and result.get("value")=={"int":"42"},"typed main VM mismatch")
    boolean=json.loads(run([genesis,"typed","run",typed,"--function","flip","--arg","false"],capture_output=True).stdout)
    require(boolean.get("outcome")=="returned" and boolean.get("value")=={"bool":True},"typed Bool VM mismatch")
    for language,needle in EXPECTED_TARGETS.items():
        out=run([genesis,"typed","convert",typed,"--to",language],capture_output=True).stdout
        require(b"flip" in out and needle.encode() in out,"typed conversion missing expected output")
    typed_caps=json.loads(run([genesis,"typed","capabilities"],capture_output=True).stdout)
    require(set(typed_caps.get("export",[]))==set(EXPECTED_TARGETS)|{"javascript","cpp","typescript","java","wat","zig","kotlin","csharp","swift"} and
            set(typed_caps.get("source_import_languages",[]))==set(EXPECTED_TARGETS)|{"javascript","java","typescript","kotlin","csharp","swift","zig","cpp","wat"} and
            set(typed_caps.get("metadata_import",[]))==set(EXPECTED_TARGETS),
            "typed source/metadata import language scope differs")
    js=run([genesis,"typed","convert",typed,"--to","javascript"],capture_output=True).stdout
    require(b"export function dur_fn_main()" in js and b"BigInt" in js and b"DurTrap" in js,"typed JS export missing")
    annotated=work/"annotated preview.mjs"
    annotated.write_text("/** @param {bigint} a @returns {bigint} */\nfunction bits(a){ return a ^ 1n; }\n/** @returns {bigint} */\nfunction main(){ return bits(43n); }\n",encoding="utf-8")
    recovered=run([genesis,"typed","import-source",annotated,"--from","javascript"],capture_output=True).stdout
    recovered_file=work/"recovered annotated preview.dur";recovered_file.write_bytes(recovered)
    value=json.loads(run([genesis,"typed","run",recovered_file],capture_output=True).stdout)
    require(value.get("outcome")=="returned" and value.get("value")=={"int":"42"},"annotated JS source import VM mismatch")
    side=work/"annotated forbidden metadata.durir";side.write_bytes(wire)
    nope=subprocess.run([str(genesis),"typed","import",str(annotated),"--from","javascript","--ir",str(side)],capture_output=True,timeout=30)
    require(nope.returncode!=0 and not nope.stdout,"JS metadata unexpectedly accepted")
    scalar_java=work/"JavaScalar.java"
    scalar_java.write_text("public final class JavaScalar { public static long bits(long a){ return a ^ 1L; } public static long main(){ return bits(43L); } }\n",encoding="utf-8")
    java_recovered=run([genesis,"typed","import-source",scalar_java,"--from","java"],capture_output=True).stdout
    java_recovered_file=work/"recovered scalar java.dur";java_recovered_file.write_bytes(java_recovered)
    value=json.loads(run([genesis,"typed","run",java_recovered_file],capture_output=True).stdout)
    require(value.get("outcome")=="returned" and value.get("value")=={"int":"42"},"scalar Java source import VM mismatch")
    nope_java=subprocess.run([str(genesis),"typed","import",str(scalar_java),"--from","java","--ir",str(side)],capture_output=True,timeout=30)
    require(nope_java.returncode!=0 and not nope_java.stdout,"Java metadata unexpectedly accepted")
    scalar_ts=work/"scalar preview.mts"
    scalar_ts.write_text("export function bits(a:bigint):bigint { return a ^ 1n; }\nexport function main():bigint { return bits(43n); }\n",encoding="utf-8")
    ts_recovered=run([genesis,"typed","import-source",scalar_ts,"--from","typescript"],capture_output=True).stdout
    ts_recovered_file=work/"recovered scalar ts.dur";ts_recovered_file.write_bytes(ts_recovered)
    value=json.loads(run([genesis,"typed","run",ts_recovered_file],capture_output=True).stdout)
    require(value.get("outcome")=="returned" and value.get("value")=={"int":"42"},"scalar TypeScript source import VM mismatch")
    nope_ts=subprocess.run([str(genesis),"typed","import",str(scalar_ts),"--from","typescript","--ir",str(side)],capture_output=True,timeout=30)
    require(nope_ts.returncode!=0 and not nope_ts.stdout,"TypeScript metadata unexpectedly accepted")
    scalar_kt=work/"scalar preview.kt"
    scalar_kt.write_text(KOTLIN_SOURCE,encoding="utf-8")
    kt_recovered=run([genesis,"typed","import-source",scalar_kt,"--from","kotlin"],capture_output=True).stdout
    kt_recovered_file=work/"recovered scalar kotlin.dur";kt_recovered_file.write_bytes(kt_recovered)
    value=json.loads(run([genesis,"typed","run",kt_recovered_file],capture_output=True).stdout)
    require(value.get("outcome")=="returned" and value.get("value")=={"int":"42"},"scalar Kotlin source import VM mismatch")
    nope_kt=subprocess.run([str(genesis),"typed","import",str(scalar_kt),"--from","kotlin","--ir",str(side)],capture_output=True,timeout=30)
    require(nope_kt.returncode!=0 and not nope_kt.stdout,"Kotlin metadata unexpectedly accepted")
    scalar_cs=work/"scalar preview.cs"
    scalar_cs.write_text(CSHARP_SOURCE,encoding="utf-8")
    cs_recovered=run([genesis,"typed","import-source",scalar_cs,"--from","csharp"],capture_output=True).stdout
    cs_recovered_file=work/"recovered scalar csharp.dur";cs_recovered_file.write_bytes(cs_recovered)
    value=json.loads(run([genesis,"typed","run",cs_recovered_file],capture_output=True).stdout)
    require(value.get("outcome")=="returned" and value.get("value")=={"int":"42"},"scalar C# source import VM mismatch")
    nope_cs=subprocess.run([str(genesis),"typed","import",str(scalar_cs),"--from","csharp","--ir",str(side)],capture_output=True,timeout=30)
    require(nope_cs.returncode!=0 and not nope_cs.stdout,"C# metadata unexpectedly accepted")
    scalar_swift=work/"scalar preview.swift"
    scalar_swift.write_text(SWIFT_SOURCE,encoding="utf-8")
    swift_recovered=run([genesis,"typed","import-source",scalar_swift,"--from","swift"],capture_output=True).stdout
    swift_recovered_file=work/"recovered scalar swift.dur";swift_recovered_file.write_bytes(swift_recovered)
    value=json.loads(run([genesis,"typed","run",swift_recovered_file],capture_output=True).stdout)
    require(value.get("outcome")=="returned" and value.get("value")=={"int":"42"},"scalar Swift source import VM mismatch")
    nope_swift=subprocess.run([str(genesis),"typed","import",str(scalar_swift),"--from","swift","--ir",str(side)],capture_output=True,timeout=30)
    require(nope_swift.returncode!=0 and not nope_swift.stdout,"Swift metadata unexpectedly accepted")
    scalar_zig=work/"scalar preview.zig"
    scalar_zig.write_text(ZIG_SOURCE,encoding="utf-8")
    zig_recovered=run([genesis,"typed","import-source",scalar_zig,"--from","zig"],capture_output=True).stdout
    zig_recovered_file=work/"recovered scalar zig.dur";zig_recovered_file.write_bytes(zig_recovered)
    value=json.loads(run([genesis,"typed","run",zig_recovered_file],capture_output=True).stdout)
    require(value.get("outcome")=="returned" and value.get("value")=={"int":"42"},"scalar Zig source import VM mismatch")
    nope_zig=subprocess.run([str(genesis),"typed","import",str(scalar_zig),"--from","zig","--ir",str(side)],capture_output=True,timeout=30)
    require(nope_zig.returncode!=0 and not nope_zig.stdout,"Zig metadata unexpectedly accepted")
    scalar_cpp=work/"scalar preview.cpp"
    scalar_cpp.write_text(CPP_SOURCE,encoding="utf-8")
    cpp_recovered=run([genesis,"typed","import-source",scalar_cpp,"--from","cpp"],capture_output=True).stdout
    cpp_recovered_file=work/"recovered scalar cpp.dur";cpp_recovered_file.write_bytes(cpp_recovered)
    value=json.loads(run([genesis,"typed","run",cpp_recovered_file],capture_output=True).stdout)
    require(value.get("outcome")=="returned" and value.get("value")=={"int":"42"},"scalar C++17 source import VM mismatch")
    nope_cpp=subprocess.run([str(genesis),"typed","import",str(scalar_cpp),"--from","cpp","--ir",str(side)],capture_output=True,timeout=30)
    require(nope_cpp.returncode!=0 and not nope_cpp.stdout,"C++17 metadata unexpectedly accepted")
    scalar_wat=work/"scalar preview.wat"
    scalar_wat.write_text(WAT_SOURCE,encoding="utf-8")
    wat_recovered=run([genesis,"typed","import-source",scalar_wat,"--from","wat"],capture_output=True).stdout
    wat_recovered_file=work/"recovered scalar wat.dur";wat_recovered_file.write_bytes(wat_recovered)
    value=json.loads(run([genesis,"typed","run",wat_recovered_file],capture_output=True).stdout)
    require(value.get("outcome")=="returned" and value.get("value")=={"int":"42"},"scalar WAT source import VM mismatch")
    nope_wat=subprocess.run([str(genesis),"typed","import",str(scalar_wat),"--from","wat","--ir",str(side)],capture_output=True,timeout=30)
    require(nope_wat.returncode!=0 and not nope_wat.stdout,"WAT metadata unexpectedly accepted")
    # Execute only a known bundled test fixture in CI, never arbitrary user-generated JS inside Studio.
    generated=work/"typed preview.mjs";generated.write_bytes(js)
    output=run(["node",generated],capture_output=True).stdout
    require(output==b"42\n","exported JS fixture result differs from VM")
    cpp=run([genesis,"typed","convert",typed,"--to","cpp"],capture_output=True).stdout
    require(b"checked C++17" in cpp and b"namespace dur_genesis" in cpp and b"dur_fn_main" in cpp and b"DurTrap" in cpp,
            "typed C++17 export missing")
    ts=run([genesis,"typed","convert",typed,"--to","typescript"],capture_output=True).stdout
    require(b"typed TypeScript ESM export" in ts and b"dur_fn_main(): bigint" in ts and b"boolean" in ts and b"DurTrapKind" in ts,
            "typed TypeScript export missing")
    java=run([genesis,"typed","convert",typed,"--to","java"],capture_output=True).stdout
    require(b"public final class DurProgram" in java and b"dur_fn_main" in java and b"Boolean" in java and b"DurTrap" in java,
            "typed Java export missing")
    wat=run([genesis,"typed","convert",typed,"--to","wat"],capture_output=True).stdout
    require(b"typed WebAssembly text" in wat and b"(module" in wat and b"dur_last_trap" in wat and b"dur_fn_main" in wat,
            "typed WAT text export missing")
    zig=run([genesis,"typed","convert",typed,"--to","zig"],capture_output=True).stdout
    require(b"typed Zig export" in zig and b"pub const DurError" in zig and b"pub fn dur_fn_main()" in zig and b"@compileError" in zig,
            "typed Zig text export missing")
    kotlin=run([genesis,"typed","convert",typed,"--to","kotlin"],capture_output=True).stdout
    require(b"typed Kotlin/JVM export" in kotlin and b"object DurProgram" in kotlin and b"fun dur_fn_main(): Long" in kotlin and b"DurTrap" in kotlin,
            "typed Kotlin text export missing")
    csharp=run([genesis,"typed","convert",typed,"--to","csharp"],capture_output=True).stdout
    require(b"typed C# export" in csharp and b"public static class DurProgram" in csharp and b"public static long dur_fn_main()" in csharp and b"DurTrap" in csharp,
            "typed C# text export missing")
    generic_two=work/"generic two preview.dur"
    generic_two.write_text(GENERIC_TWO,encoding="utf-8")
    checked=run([genesis,"typed","check",generic_two],capture_output=True).stdout
    require(b"5 functions" in checked,"two generic parameter check mismatch")
    generic_ir=run([genesis,"typed","ir",generic_two],capture_output=True).stdout
    require(all(b"fn first__genesis_"+x in generic_ir for x in (b"bool_bool",b"bool_i64",b"i64_bool",b"i64_i64")),
            "two generic parameter specializations missing")
    observed=json.loads(run([genesis,"typed","run",generic_two],capture_output=True).stdout)
    require(observed.get("outcome")=="returned" and observed.get("value")=={"int":"42"},"two generic parameter VM mismatch")
    marker=work/"generic marker preview.dur";marker.write_text(GENERIC_MARKER,encoding="utf-8")
    checked_marker=run([genesis,"typed","check",marker],capture_output=True).stdout
    require(b"2 functions" in checked_marker,"marker generic check mismatch")
    marker_ir=run([genesis,"typed","ir",marker],capture_output=True).stdout
    require(b"fn first " in marker_ir and b"i64 x:i64 y:bool" in marker_ir and b"trait Numeric" not in marker_ir,"marker IR mismatch")
    marker_run=json.loads(run([genesis,"typed","run",marker],capture_output=True).stdout)
    require(marker_run.get("outcome")=="returned" and marker_run.get("value")=={"int":"42"},"marker generic VM mismatch")
    invalid_marker=work/"invalid marker preview.dur";invalid_marker.write_text(GENERIC_MARKER.replace("impl Numeric for int {}","impl Numeric for bool {}"),encoding="utf-8")
    refusal=subprocess.run([str(genesis),"typed","check",str(invalid_marker)],capture_output=True,timeout=30)
    require(refusal.returncode!=0 and not refusal.stdout,"missing direct marker implementation accepted")
    trait=work/"static trait preview.dur";trait.write_text(STATIC_TRAIT,encoding="utf-8")
    trait_checked=run([genesis,"typed","check",trait],capture_output=True).stdout
    require(b"3 functions" in trait_checked,"static trait check mismatch")
    trait_ir=run([genesis,"typed","ir",trait],capture_output=True).stdout
    require(b"fn __genesis_trait_Score_bool_calc" in trait_ir and b"fn __genesis_trait_Score_i64_calc" in trait_ir and b"trait Score" not in trait_ir,"static trait concrete IR mismatch")
    trait_run=json.loads(run([genesis,"typed","run",trait],capture_output=True).stdout)
    require(trait_run.get("outcome")=="returned" and trait_run.get("value")=={"int":"42"},"static trait VM mismatch")
    invalid_trait=work/"invalid static trait preview.dur";invalid_trait.write_text(STATIC_TRAIT.replace("Score::int::calc(","Score::auto::calc("),encoding="utf-8")
    refusal=subprocess.run([str(genesis),"typed","check",str(invalid_trait)],capture_output=True,timeout=30)
    require(refusal.returncode!=0 and not refusal.stdout,"implicit static trait dispatch accepted")
    swift=run([genesis,"typed","convert",typed,"--to","swift"],capture_output=True).stdout
    require(b"typed Swift export" in swift and b"public enum DurTrap" in swift and b"public func dur_fn_main() throws -> Int64" in swift,
            "typed Swift text export missing")
    two_trait=work/"two static methods preview.dur";two_trait.write_text(TWO_STATIC_METHODS,encoding="utf-8")
    trait_checked=run([genesis,"typed","check",two_trait],capture_output=True).stdout
    require(b"5 functions" in trait_checked,"two-method trait check mismatch")
    trait_ir=run([genesis,"typed","ir",two_trait],capture_output=True).stdout
    require(all(b"fn __genesis_trait_Duo_"+n in trait_ir for n in (b"bool_pick",b"bool_score",b"i64_pick",b"i64_score")),
            "two-method concrete IR mismatch")
    trait_run=json.loads(run([genesis,"typed","run",two_trait],capture_output=True).stdout)
    require(trait_run.get("outcome")=="returned" and trait_run.get("value")=={"int":"42"},"two-method trait VM mismatch")
    invalid_trait=work/"cyclic trait preview.dur";invalid_trait.write_text(TWO_STATIC_METHODS.replace("return a;","return Duo::int::score(a,b);",1),encoding="utf-8")
    refusal=subprocess.run([str(genesis),"typed","check",str(invalid_trait)],capture_output=True,timeout=30)
    require(refusal.returncode!=0 and not refusal.stdout,"cross-method dispatch cycle accepted")
    sums=work/"option result preview.dur";sums.write_text(OPTION_RESULT,encoding="utf-8")
    sum_check=run([genesis,"typed","check",sums],capture_output=True).stdout
    require(b"7 functions" in sum_check,"local standard sum check mismatch")
    sum_ir=run([genesis,"typed","ir",sums],capture_output=True).stdout
    require(b"fn option_value " in sum_ir and b"fn result_value " in sum_ir and b"fn genesis_join_1_1 " in sum_ir and b"Option<int>" not in sum_ir,"local standard sum IR mismatch")
    sum_vm=json.loads(run([genesis,"typed","run",sums],capture_output=True).stdout)
    require(sum_vm.get("outcome")=="returned" and sum_vm.get("value")=={"int":"42"},"local standard sums VM mismatch")
    for function,args,value in [("option_value",["false","19"],"0"),("result_value",["true","21"],"21")]:
        branch=json.loads(run([genesis,"typed","run",sums,"--function",function,"--arg",args[0],"--arg",args[1]],capture_output=True).stdout)
        require(branch.get("value")=={"int":value},"local standard sum branch mismatch")
    invalid_sum=work/"nonexhaustive option preview.dur";invalid_sum.write_text(OPTION_RESULT.replace("Option::None => { return 0; }",""),encoding="utf-8")
    refusal=subprocess.run([str(genesis),"typed","check",str(invalid_sum)],capture_output=True,timeout=30)
    require(refusal.returncode!=0 and not refusal.stdout,"nonexhaustive match accepted")
    go_source=work/"go-source-project";go_source.mkdir()
    go_main=b"package durproject\nfunc main() int64 { return value() }\n";go_lib=b"package durproject\nfunc value() int64 { return 42 }\n"
    go_manifest=("GOSOURCEPROJECT 1\nname demo\nversion 0.1.0\npackage durproject\nentry main.go "+hashlib.sha256(go_main).hexdigest()+"\nmodule lib.go "+hashlib.sha256(go_lib).hexdigest()+"\n").encode("ascii")
    for member,data in [("main.go",go_main),("lib.go",go_lib),("go.import",go_manifest)]: (go_source/member).write_bytes(data)
    go_pin=hashlib.sha256(go_manifest).hexdigest();go_target=work/"go-recovered-project"
    report=json.loads(run([genesis,"typed","project","import-source",go_source,"--from","go","--manifest-sha256",go_pin,"--into",go_target],capture_output=True).stdout)
    require(report.get("profile")=="genesis-typed-go-project-source-import-v1" and report.get("source_manifest_sha256")==go_pin and report.get("executed") is False and report.get("proof") is False and report.get("locked") is True,"Go source project receipt mismatch")
    require(sorted(p.name for p in go_target.iterdir())==["dur.lock","dur.project","lib.dur","main.dur","project.durir"],"Go recovered project membership mismatch")
    observed=json.loads(run([genesis,"typed","project","run",go_target],capture_output=True).stdout)
    require(observed.get("value")=={"int":"42"},"Go source project explicit test VM mismatch")
    refused=work/"go-refused-project";bad=subprocess.run([str(genesis),"typed","project","import-source",str(go_source),"--from","go","--manifest-sha256","0"*64,"--into",str(refused)],capture_output=True,timeout=30)
    require(bad.returncode!=0 and not refused.exists(),"Go source project accepted wrong independent pin")
    require((go_source/"go.import").read_bytes()==go_manifest and (go_source/"main.go").read_bytes()==go_main and (go_source/"lib.go").read_bytes()==go_lib,"Go source project modified input")
    rust_source=work/"rust-source-project";rust_source.mkdir()
    rust_main=b'include!("unit.rs");\npub fn main() -> i64 { return value(); }\n';rust_lib=b"pub fn value() -> i64 { return 42i64; }\n"
    rust_manifest=("RUSTSOURCEPROJECT 1\nname demo\nversion 0.1.0\ncrate durproject\nentry lib.rs "+hashlib.sha256(rust_main).hexdigest()+"\nmodule unit.rs "+hashlib.sha256(rust_lib).hexdigest()+"\n").encode("ascii")
    for member,data in [("lib.rs",rust_main),("unit.rs",rust_lib),("rust.import",rust_manifest)]: (rust_source/member).write_bytes(data)
    rust_pin=hashlib.sha256(rust_manifest).hexdigest();rust_target=work/"rust-recovered-project"
    report=json.loads(run([genesis,"typed","project","import-source",rust_source,"--from","rust","--manifest-sha256",rust_pin,"--into",rust_target],capture_output=True).stdout)
    require(report.get("profile")=="genesis-typed-rust-project-source-import-v1" and report.get("source_manifest_sha256")==rust_pin and report.get("executed") is False and report.get("proof") is False and report.get("locked") is True,"Rust source project receipt mismatch")
    require(sorted(p.name for p in rust_target.iterdir())==["dur.lock","dur.project","lib.dur","project.durir","unit.dur"],"Rust recovered project membership mismatch")
    observed=json.loads(run([genesis,"typed","project","run",rust_target],capture_output=True).stdout)
    require(observed.get("value")=={"int":"42"},"Rust source project explicit test VM mismatch")
    refused=work/"rust-refused-project";bad=subprocess.run([str(genesis),"typed","project","import-source",str(rust_source),"--from","rust","--manifest-sha256","0"*64,"--into",str(refused)],capture_output=True,timeout=30)
    require(bad.returncode!=0 and not refused.exists(),"Rust source project accepted wrong independent pin")
    require((rust_source/"rust.import").read_bytes()==rust_manifest and (rust_source/"lib.rs").read_bytes()==rust_main and (rust_source/"unit.rs").read_bytes()==rust_lib,"Rust source project modified input")
    c_source=work/"c-source-project";c_source.mkdir()
    c_header=b'#include <stdbool.h>\n#include <stdint.h>\nint64_t dp_entry(void);\nint64_t dp_value(void);\n'
    c_main=b'#include "durproject.h"\nint64_t dp_entry(void) { return dp_value(); }\n'
    c_lib=b'#include "durproject.h"\nint64_t dp_value(void) { return INT64_C(42); }\n'
    c_manifest=("CSOURCEPROJECT 1\nname demo\nversion 0.1.0\nlibrary durproject\nheader durproject.h "+hashlib.sha256(c_header).hexdigest()+"\nentry lib.c "+hashlib.sha256(c_main).hexdigest()+"\nmodule unit.c "+hashlib.sha256(c_lib).hexdigest()+"\n").encode()
    for member,data in [("lib.c",c_main),("unit.c",c_lib),("durproject.h",c_header),("c.import",c_manifest)]: (c_source/member).write_bytes(data)
    c_pin=hashlib.sha256(c_manifest).hexdigest();c_target=work/"c-recovered-project"
    report=json.loads(run([genesis,"typed","project","import-source",c_source,"--from","c","--manifest-sha256",c_pin,"--into",c_target],capture_output=True).stdout)
    require(report.get("profile")=="genesis-typed-c-project-source-import-v1" and report.get("source_manifest_sha256")==c_pin and report.get("source_header_sha256")==hashlib.sha256(c_header).hexdigest() and report.get("executed") is False and report.get("proof") is False and report.get("locked") is True,"C11 source project receipt mismatch")
    value=json.loads(run([genesis,"typed","project","run",c_target],capture_output=True).stdout)
    require(value.get("outcome")=="returned" and value.get("value")=={"int":"42"},"C11 source project VM mismatch")
    refused=work/"c-refused-project";bad=subprocess.run([str(genesis),"typed","project","import-source",str(c_source),"--from","c","--manifest-sha256","0"*64,"--into",str(refused)],capture_output=True,timeout=30)
    require(bad.returncode!=0 and not refused.exists(),"C11 source project accepted wrong independent pin")
    require((c_source/"c.import").read_bytes()==c_manifest and (c_source/"lib.c").read_bytes()==c_main and (c_source/"unit.c").read_bytes()==c_lib and (c_source/"durproject.h").read_bytes()==c_header,"C11 source project modified input")
    # External WABT assembly and actual WebAssembly execution are optional
    # development tests, not installer or Studio runtime dependencies.

    # Optional javac and runtime tests do not become end-user installer prerequisites.

    # Optional tsc type-check and emitted Node execution are separate native
    # development tests. The installer does not require user TypeScript tools.

    # Native compilation is covered by the dedicated Linux C++ test when
    # a compiler is available. The installer does not require user C++ tools.

    for target,triple in (("arm64-macos","arm64-apple-macosx11.0.0"),("arm64-linux","aarch64-unknown-linux-gnu"),("x86_64-linux","x86_64-unknown-linux-gnu")):
        llvm=run([genesis,"typed","llvm",typed,"--target",target],capture_output=True).stdout
        require(f'target triple = "{triple}"'.encode() in llvm and b"@dur8_flip" in llvm,"typed LLVM inspection missing target or function")
    lazy=work/"typed lazy preview.dur"
    lazy.write_text(TYPED_LAZY,encoding="utf-8")
    main=json.loads(run([genesis,"typed","run",lazy],capture_output=True).stdout)
    skip=json.loads(run([genesis,"typed","run",lazy,"--function","guard","--arg","false","--arg","0"],capture_output=True).stdout)
    trap=json.loads(run([genesis,"typed","run",lazy,"--function","guard","--arg","true","--arg","0"],capture_output=True).stdout)
    require(main.get("value")=={"int":"42"} and skip.get("value")=={"bool":False} and trap.get("trap",{}).get("kind")=="division_by_zero","typed lazy return smoke failed")
    project=work/"typed-project"
    run([genesis,"typed","new",project],capture_output=True)
    source=project/"main.dur"
    source.write_bytes(source.read_bytes()+b"\nint test_ready(){if(ready(true)){return 0;}else{return 1;}}\n")
    run([genesis,"typed","project","lock",project],capture_output=True)
    run([genesis,"typed","project","check",project],capture_output=True)
    run([genesis,"typed","project","build",project],capture_output=True)
    obs=json.loads(run([genesis,"typed","project","run",project],capture_output=True).stdout)
    report=json.loads(run([genesis,"typed","project","test",project],capture_output=True).stdout)
    require(obs.get("value")=={"int":"42"} and report.get("profile")=="genesis-typed-project-test-v1"
            and report.get("passed")==1,"typed DPM package smoke failed")
    # Actual typed dependency-intent admission in both CLI and Studio native packages.
    intent_registry=work/"intent-registry";intent_registry.mkdir()
    pkg_inventory=json.loads(run([genesis,"typed","project","inventory",project],capture_output=True).stdout)
    pkg_lock=hashlib.sha256((project/"dur.lock").read_bytes()).hexdigest()
    run([genesis,"typed","project","pack",project,"--lock-sha256",pkg_lock,"--budget","100"],capture_output=True)
    pack=(project/"project.durpkg").read_bytes();pack_pin=hashlib.sha256(pack).hexdigest()
    (intent_registry/(pack_pin+".durpkg")).write_bytes(pack)
    app_lock=hashlib.sha256((go_target/"dur.lock").read_bytes()).hexdigest()
    active=(f"DURDEPS 1\nproject-lock {app_lock}\n").encode("ascii")
    (go_target/"dur.deps").write_bytes(active);active_pin=hashlib.sha256(active).hexdigest()
    proposed=active+f"package {pkg_inventory['project']} {pkg_inventory['version']} {pack_pin}\n".encode("ascii")
    args=[go_target,"--lock-sha256",app_lock,"--deps-sha256",active_pin,"--registry",intent_registry,"--budget","100","--add",pkg_inventory["project"],pkg_inventory["version"],pack_pin]
    initial={p.name:p.read_bytes() for p in go_target.iterdir()}
    plan=run([genesis,"typed","project","deps-edit-plan",*args],capture_output=True).stdout
    require(plan==proposed and {p.name:p.read_bytes() for p in go_target.iterdir()}==initial,"DPM intent plan differs or modified files")
    staged=json.loads(run([genesis,"typed","project","deps-edit-lock",*args],capture_output=True).stdout)
    require(staged.get("profile")=="genesis-typed-dependency-edit-v1" and staged.get("active_dependencies_changed") is False and staged.get("executed") is False and staged.get("wrote_files") is True and staged.get("proposed_deps_sha256")==hashlib.sha256(proposed).hexdigest() and (go_target/"dur.deps.next").read_bytes()==proposed,"DPM intent stage mismatch")
    repeat=subprocess.run([str(x) for x in [genesis,"typed","project","deps-edit-lock",*args]],capture_output=True,timeout=30)
    require(repeat.returncode!=0 and (go_target/"dur.deps.next").read_bytes()==proposed and {p.name:p.read_bytes() for p in go_target.iterdir() if p.name!="dur.deps.next"}==initial,"DPM intent no-clobber or active invariant failed")
    # Actual new-project-only activation with independently supplied candidate pin.
    activated=work/"activated-project";before_activation={p.name:p.read_bytes() for p in go_target.iterdir()}
    activation_args=[go_target,"--lock-sha256",app_lock,"--deps-sha256",active_pin,"--proposed-sha256",hashlib.sha256(proposed).hexdigest(),"--registry",intent_registry,"--budget","100","--into",activated]
    activation=json.loads(run([genesis,"typed","project","deps-activate",*activation_args],capture_output=True).stdout)
    require(activation.get("profile")=="genesis-typed-dependency-activation-v1" and activation.get("new_project") is True and activation.get("original_project_changed") is False and activation.get("artifact_regenerated") is True and activation.get("executed") is False and activation.get("wrote_files") is True and (activated/"dur.deps").read_bytes()==proposed and not (activated/"dur.deps.next").exists(),"DPM activation new-project receipt mismatch")
    activate_repeat=subprocess.run([str(x) for x in [genesis,"typed","project","deps-activate",*activation_args]],capture_output=True,timeout=30)
    require(activate_repeat.returncode!=0 and (activated/"dur.deps").read_bytes()==proposed and {p.name:p.read_bytes() for p in go_target.iterdir()}==before_activation,"DPM activation no-clobber or original invariant failed")
    # Actual independently pinned catalog and read-only version resolver.
    catalog=(f"DURREGISTRY 1\npackage {pkg_inventory['project']} {pkg_inventory['version']} {pack_pin}\n").encode("ascii")
    observed=run([genesis,"typed","registry","catalog",intent_registry,"--budget","100"],capture_output=True).stdout
    require(observed==catalog,"DPM catalog canonical observation mismatch")
    catalog_pin=hashlib.sha256(catalog).hexdigest();before_resolve={p.name:p.read_bytes() for p in go_target.iterdir()}
    args=[go_target,"--lock-sha256",app_lock,"--registry",intent_registry,"--catalog-sha256",catalog_pin,"--budget","100","--require",pkg_inventory["project"],"="+pkg_inventory["version"]]
    resolved=run([genesis,"typed","project","deps-resolve",*args],capture_output=True).stdout
    require(resolved==proposed and {p.name:p.read_bytes() for p in go_target.iterdir()}==before_resolve,"DPM resolver plan or no-write invariant mismatch")
    args[args.index("--catalog-sha256")+1]="0"*64
    refused=subprocess.run([str(x) for x in [genesis,"typed","project","deps-resolve",*args]],capture_output=True,timeout=30)
    require(refused.returncode!=0 and not refused.stdout and {p.name:p.read_bytes() for p in go_target.iterdir()}==before_resolve,"DPM resolver accepted wrong independent catalog pin")
    fmt_root=work/"format-preview";fmt_root.mkdir()
    manifest=b"DURPROJECT 2\nname fmt-preview\nversion 1.0.0\nprofile typed\nentry main.dur\n"
    fmt_file=fmt_root/"main.dur";(fmt_root/"dur.project").write_bytes(manifest)
    clean=b"int main() {\n    return unresolved;\n}\n";fmt_file.write_bytes(clean)
    clean_r=json.loads(run([genesis,"typed","project","fmt-check",fmt_root],capture_output=True).stdout)
    require(clean_r.get("profile")=="genesis-typed-project-fmt-check-v1" and clean_r.get("clean") is True
            and clean_r.get("type_checked") is False and clean_r.get("lock_checked") is False and clean_r.get("wrote_files") is False,
            "DPM clean layout-only report mismatch")
    dirty=b"  int main() {\n\treturn 42;   \n    }\n";fmt_file.write_bytes(dirty)
    fmt_lock=fmt_root/"dur.lock";fmt_lock.write_bytes(b"stale lock ignored")
    raw=subprocess.run([str(genesis),"typed","project","fmt-check",str(fmt_root)],capture_output=True,timeout=30)
    report=json.loads(raw.stdout)
    require(raw.returncode==1 and report.get("clean") is False and report.get("sources",[{}])[0].get("status")=="format_needed"
            and report.get("wrote_files") is False and fmt_file.read_bytes()==dirty and fmt_lock.read_bytes()==b"stale lock ignored"
            and (fmt_root/"dur.project").read_bytes()==manifest and sorted(x.name for x in fmt_root.iterdir())==["dur.lock","dur.project","main.dur"],
            "DPM formatting-needed report or no-write invariant failed")
    print("Bundled typed IR8: VM42 and Bool true; C/Rust/Python/Go/JavaScript/C++17/TypeScript/Java/WAT/Zig/Kotlin/C#/Swift text export, Node ESM fixture42; typed DPM run/test",flush=True)


def ui_smoke(executable,folder,work):
    marker=work/"ui.result"
    logfile=work/"electron.log"
    env=os.environ.copy()
    for name in ("DUR_COMPILER_PATH","DUR_GENESIS_PATH","ELECTRON_RUN_AS_NODE"):
        env.pop(name,None)
    env.update(DUR_STUDIO_SMOKE_RESULT=str(marker),DUR_STUDIO_REQUIRE_GENESIS="1",
               ELECTRON_ENABLE_LOGGING="1",ELECTRON_LOG_FILE=str(logfile))
    # Only the smoke entrypoint accepts this trusted CI runtime location.
    # User sessions require an explicit native chooser and independent SHA.
    env.pop("DUR_STUDIO_TRINITY_SMOKE_NODE",None)
    if os.name!="nt":
        node=shutil.which("node")
        require(node is not None,"native Trinity smoke requires local Node")
        env["DUR_STUDIO_TRINITY_SMOKE_NODE"]=str(Path(node).resolve())
    argv=[str(executable),f"--user-data-dir={work/'profile'}",
          "--enable-logging=file",f"--log-file={logfile}","--dur-studio-smoke"]
    try:
        p=subprocess.run(argv,cwd=folder,env=env,timeout=120)
        failure=f"exit {p.returncode}" if p.returncode else ""
    except subprocess.TimeoutExpired:
        failure="UI timeout"
    observed=LEGACY.read_smoke_log(marker).strip()
    if failure or observed!="ok:genesis-python-project-morph-graph-lock":
        print(f"Preview UI smoke: process={failure or 'exit 0'}; marker={observed or 'no marker'}\n{LEGACY.read_smoke_log(logfile)}",flush=True)
        raise RuntimeError("extracted Studio did not confirm both compiler UI paths")
    print("Extracted desktop app: Run 42; real IR6+IR7+logical+Boolean Live Morph C/Rust/Python/Go; explicit typed IR8 Morph and actual typed Check/Run/trap/recovery, bad buffer rejected; real legacy and typed DPM project tests; typed source and metadata imports; read-only typed IR8 and LLVM inspection; exclusive Save As with exact output and no clobber; IR8 UTF-8 source-span navigator; actual read-only typed DPM v2/v3 inventory and SHA-bound source preview and exact bounded read-only editor snapshot comparison; explicit Typed DPM first-lock creation with cancellation, no overwrite and actual verified inventory; explicit independent SHA-256 pin and budget verification of existing artifact, no execution; explicit Time Machine typed VM recording and exact reversible snapshot navigation, trap and truncated prefix; opt-in typed live compiler diagnostics with actual UTF-8 byte caret and stale-result clearing; active document literal search with exact Unicode selection and stale-offset clearing; locked Typed DPM documentation with exact lock and signature display; explicit independently pinned pure typed package VM, returned and trapped outcomes; exact editor line and Unicode column navigation; lexical paired bracket navigation with comment and malformed-group refusal; real editor multiline indent and unindent with undo; imported recorded Sentinel status viewer only, no proof verification; actual Shield fuel and logical scalar slot preflight and explicitly bounded VM return/trap; content-addressed registry publish, verify, explicit VM return, wrong pin, no clobber and low-budget refusal.",flush=True)


def smoke_zip(artifact,variant,expected):
    win=variant.startswith("Windows")
    with tempfile.TemporaryDirectory(prefix="studio genesis smoke ",ignore_cleanup_errors=True) as raw:
        temp=Path(raw).resolve()
        if win:
            LEGACY.normal_windows_extract(artifact,temp)
        else:
            run(["ditto","-x","-k",artifact,temp],timeout=180)
        folder=temp/DISPLAY
        smoke_folder(folder,variant,expected,temp)

def smoke_folder(folder,variant,expected,temp):
    win=variant.startswith("Windows")
    exe,resources=paths(folder,win)
    compilers=compiler_paths(resources,win)
    require(exe.is_file(),"missing packaged application")
    require((folder/"START-HERE.txt").is_file() and (folder/"example/ir6.dur").read_text(encoding="utf-8")==IR6 and (folder/"example/ir7.dur").read_text(encoding="utf-8")==IR7 and (folder/"example/logical.dur").read_text(encoding="utf-8")==LOGICAL and (folder/"example/bool.dur").read_text(encoding="utf-8")==BOOL and (folder/"example/typed.dur").read_text(encoding="utf-8")==TYPED and (folder/"example/typed-lazy.dur").read_text(encoding="utf-8")==TYPED_LAZY,
            "missing preview quick start/example")
    require(json.loads((resources/"app/package.json").read_text(encoding="utf-8"))["productName"]==DISPLAY,
            "incorrect preview identity")
    for p,want in zip(compilers,expected,strict=True):
        header(p,variant)
        require(sha(p)==want,"bundled binary differs from staged binary")
    if not win:
        run(["codesign","--verify","--deep","--strict",folder/(DISPLAY+".app")])
    compiler_smoke(*compilers,temp)
    verify_project_example(compilers[1],folder)
    ui_smoke(exe,folder,temp)


def name_for(variant):
    return f"DUR-Studio-Genesis-{VERSION}-{variant}.zip"


def build(variant,legacy,genesis,commit,out):
    require(variant in PLATFORMS and SHA.fullmatch(commit),"invalid preview platform/commit")
    LEGACY.check_host(variant)
    win=variant.startswith("Windows")
    require(not legacy.is_symlink() and not genesis.is_symlink(),"compiler links are not admitted")
    legacy,genesis=legacy.resolve(strict=True),genesis.resolve(strict=True)
    require(legacy!=genesis,"two distinct compiler executables are required")
    header(legacy,variant);header(genesis,variant)
    out.mkdir(parents=True,exist_ok=True)
    artifact=out/name_for(variant)
    report=artifact.with_suffix(".json")
    checksum=artifact.with_suffix(".zip.sha256")
    require(not any(os.path.lexists(p) for p in (artifact,report,checksum)),"preview output already exists")
    # Keep incomplete or failed archives private; only publish after extracted
    # native smoke has proven both binaries and GUI. No release API or upload.
    with tempfile.TemporaryDirectory(prefix=".studio-genesis-preview-",dir=out) as raw:
        work=Path(raw).resolve()
        stage=work/DISPLAY
        stage.mkdir()
        runtime=LEGACY.official_runtime(variant,work)
        if win:
            LEGACY.normal_windows_extract(runtime,stage)
            (stage/"electron.exe").rename(stage/(DISPLAY+".exe"))
        docs(stage,win)
        if not win:
            bundle=mac_bundle(runtime,stage,work)
        _,resources=paths(stage,win)
        embedded=inject(resources,legacy,genesis,win)
        if not win:
            mac_sign(bundle,embedded)
        run([embedded[1],"project","lock",stage/"example/studio-dpm-demo"],capture_output=True)
        run([embedded[1],"typed","project","lock",stage/"example/studio-typed-demo"],capture_output=True)
        run([embedded[1],"typed","project","lock",stage/"example/studio-typed-v3-demo"],capture_output=True)
        verify_project_example(embedded[1],stage)
        # Compare actual post-signing staged bytes (ad-hoc signing can change
        # Mach-O binaries) to those extracted from the ZIP.
        hashes=[sha(p) for p in embedded]
        pending=work/artifact.name
        if win:
            LEGACY.zip_windows(stage,pending)
        else:
            run(["ditto","-c","-k","--sequesterRsrc","--keepParent",stage,pending],timeout=180)
        smoke_zip(pending,variant,hashes)
        digest=sha(pending)
        record={"status":"native_smoke_passed","version":VERSION,"commit":commit,
                "platform":variant,"archive_sha256":digest,"archive_bytes":pending.stat().st_size,
                "compiler_sha256":{"dur":hashes[0],"dur-genesis":hashes[1]},
                "checks":["legacy-run-42","ir6-vm-7","ir6-c-rust-python","ir7-vm-22","ir7-c-rust-python","logical-vm-42","logical-c-rust-python","bool-vm-42","bool-c-rust-python","ui-live-morph-bool","locked-dpm-example-2-of-2","ui-dpm-tests","ui-live-morph-go","typed-vm-42-bool","ui-live-morph-typed","ui-typed-check-run-trap-and-legacy","typed-dpm-cli","ui-typed-dpm-project","locked-typed-dpm-demo-2-of-2","typed-lazy-return-cli","ui-typed-source-metadata-import","ui-typed-ir8-llvm-inspection","ui-typed-ir8-llvm-save-as","ui-typed-ir8-source-spans","ui-typed-dpm-v2-v3-inventory","ui-dpm-format-layout-only-pre-lock-no-write","locked-typed-v3-demo-inventory","ui-typed-dpm-verified-source-preview","ui-local-dpm-registry-publish-verify-run-no-clobber","ui-registry-restore-editable-locked-project-byte-exact","ui-registry-inventory-local-self-consistency-no-pin","ui-typed-javascript-export-and-annotated-source-only-import","ui-typed-cpp17-text-export","ui-typed-typescript-export-and-restricted-scalar-source-only-import","ui-typed-java-export-and-restricted-scalar-source-only-import","ui-typed-wat-text-export","ui-typed-zig-text-export","ui-typed-kotlin-text-export","ui-typed-csharp-text-export","ui-typed-swift-text-export","ui-real-two-generic-parameter-example-vm42-four-specializations","ui-real-empty-scalar-marker-example-vm42-missing-impl-refused","ui-real-explicit-static-trait-example-vm42-auto-refused","ui-real-two-static-methods-example-vm42-cycle-refused","ui-typed-typescript-source-only-import","ui-typed-project-morph-c-rust-go-python-export-verify","ui-typed-dependency-plan-audit-read-only","ui-real-local-option-result-vm42-nonexhaustive-refused","ui-pinned-go-source-project-import-vm42-no-clobber","ui-pinned-rust-source-project-import-vm42-no-clobber","ui-pinned-c-source-project-import-vm42-no-clobber","ui-restricted-kotlin-source-only-import-vm42-no-metadata","ui-restricted-csharp-source-only-import-vm42-no-metadata","ui-restricted-swift-source-only-import-vm42-no-metadata","ui-restricted-zig-source-only-import-vm42-no-metadata","ui-restricted-cpp17-source-only-import-vm42-no-metadata","ui-restricted-wat-source-only-import-vm42-no-metadata","ui-typed-dependency-intent-review-stage-no-clobber","ui-typed-dependency-activation-new-project-only","ui-typed-dependency-resolver-pinned-numeric-plan-only","ui-typed-bounded-external-dependency-graph-plan-only","ui-typed-external-graph-lock-review-no-clobber-independent-recheck",
                          "ui-trinity-platform-unsupported" if variant.startswith("Windows") else "ui-trinity-native-vm-node-finite-tests"],
                "scope":"native CI host only; not a stable release, notarization or publisher signature"}
        pending_report=work/report.name
        pending_sum=work/checksum.name
        pending_report.write_text(json.dumps(record,sort_keys=True,indent=2)+"\n",encoding="utf-8")
        pending_sum.write_text(f"{digest}  {artifact.name}\n",encoding="ascii")
        published=[]
        try:
            for src,dst in ((pending,artifact),(pending_report,report),(pending_sum,checksum)):
                os.link(src,dst)
                published.append((src,dst))
        except OSError:
            for src,dst in reversed(published):
                if dst.exists() and os.path.samefile(src,dst): dst.unlink()
            raise
    print(json.dumps(record,sort_keys=True))
    return artifact


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--platform",required=True,choices=PLATFORMS)
    p.add_argument("--legacy",required=True,type=Path)
    p.add_argument("--genesis",required=True,type=Path)
    p.add_argument("--commit",required=True)
    p.add_argument("--out",required=True,type=Path)
    a=p.parse_args()
    try:
        build(a.platform,a.legacy,a.genesis,a.commit,a.out)
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as err:
        p.exit(1,f"Studio preview: {err}\n")

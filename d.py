#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import os
import re
import time
import sys
import json
import winreg
import psutil
from datetime import datetime
from pathlib import Path
import xml.etree.ElementTree as ET


class Tracker:
    def __init__(self):
        self.steam_path = self.find_steam_path()
        self.content_log_path = None
        self.library_folders_path = None

        if self.steam_path:
            print(f"Steam найден: {self.steam_path}")
            self.content_log_path = self.steam_path / "logs" / "content_log.txt"
            self.library_folders_path = self.steam_path / "steamapps" / "libraryfolders.vdf"
        else:
            print("Steam не найден")
            self.steam_path = self.find_steam()
            if self.steam_path:
                print(f"Steam найден через: {self.steam_path}")

    def find_steam_path(self):
        try:
            reg_key = winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"SOFTWARE\WOW6432Node\Valve\Steam"
            )
            steam_path = winreg.QueryValueEx(reg_key, "InstallPath")[0]
            winreg.CloseKey(reg_key)
            return Path(steam_path)
        except FileNotFoundError:
            try:
                reg_key = winreg.OpenKey(
                    winreg.HKEY_LOCAL_MACHINE,
                    r"SOFTWARE\Valve\Steam"
                )
                steam_path = winreg.QueryValueEx(reg_key, "InstallPath")[0]
                winreg.CloseKey(reg_key)
                return Path(steam_path)
            except FileNotFoundError:
                return None

    def find_steam(self):
        for proc in psutil.process_iter(['name', 'exe']):
            try:
                if proc.info['name'] and 'steam' in proc.info['name'].lower():
                    exe_path = proc.info['exe']
                    if exe_path:
                        steam_path = Path(exe_path).parent
                        return steam_path
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue
        return None

    def procheck(self):
        for proc in psutil.process_iter(['name']):
            try:
                if proc.info['name'] and 'steam' in proc.info['name'].lower():
                    return True
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue
        return False

    def netcheck(self):
        try:
            for proc in psutil.process_iter(['name', 'connections']):
                if proc.info['name'] and 'steam' in proc.info['name'].lower():
                    try:
                        connections = proc.connections(kind='inet')
                        for conn in connections:
                            if conn.status == psutil.CONN_ESTABLISHED:
                                net_io = psutil.net_io_counters(pernic=True)
                                time.sleep(1)
                                net_io_after = psutil.net_io_counters(pernic=True)
                                for interface in net_io:
                                    bytes_recv = net_io_after[interface].bytes_recv - net_io[interface].bytes_recv
                                    bytes_sent = net_io_after[interface].bytes_sent - net_io[interface].bytes_sent
                                    if bytes_recv > 1024:
                                        speed_mbps = bytes_recv / 1024 / 1024
                                        return speed_mbps
                    except:
                        continue
        except:
            pass
        return 0

    def get_app(self):
        try:
            downloading_games = []
            downloading_path = self.steam_path / "steamapps" / "downloading"
            if downloading_path.exists():
                for app_id in downloading_path.iterdir():
                    if app_id.is_dir():
                        acf_files = list(self.steam_path.glob("steamapps/appmanifest_*.acf"))
                        for acf_file in acf_files:
                            try:
                                with open(acf_file, 'r', encoding='utf-8') as f:
                                    content = f.read()
                                if f'"appid"\t\t"{app_id.name}"' in content:
                                    name_match = re.search(r'"name"\t\t"([^"]+)"', content)
                                    if name_match:
                                        downloading_games.append({
                                            'appid': app_id.name,
                                            'name': name_match.group(1)
                                        })
                            except:
                                continue
            return downloading_games
        except:
            return []

    def get_log(self):
        log_files = []
        logs_dir = self.steam_path / "logs"
        if logs_dir.exists():
            for log_file in logs_dir.glob("*log*.txt"):
                log_files.append(log_file)
        log_files.sort(key=lambda x: x.stat().st_mtime if x.exists() else 0, reverse=True)
        game_name = None
        download_status = "Неактивно"
        download_speed = "0 MB/s"
        last_activity_time = None
        for log_file in log_files[:3]:
            try:
                with open(log_file, 'r', encoding='utf-8', errors='ignore') as f:
                    lines = f.readlines()
                for line in reversed(lines[-100:]):
                    line_lower = line.lower()
                    speed_patterns = [
                        r'(\d+\.?\d*)\s*(mb|kb)/s',
                        r'(\d+\.?\d*)\s*(m|k)b/s',
                        r'download rate:\s*(\d+\.?\d*)\s*(mb|kb)',
                        r'speed:\s*(\d+\.?\d*)\s*(mb|kb)/s'
                    ]
                    for pattern in speed_patterns:
                        match = re.search(pattern, line_lower)
                        if match:
                            download_speed = f"{match.group(1)} {match.group(2).upper()}B/s"
                            last_activity_time = datetime.now()
                    if 'appid' in line_lower and 'downloading' in line_lower:
                        appid_match = re.search(r'appid\s+(\d+)', line_lower)
                        if appid_match:
                            appid = appid_match.group(1)
                            game_name = self.game_by_id(appid)
                    if 'downloading' in line_lower:
                        download_status = "Загружается"
                    elif 'paused' in line_lower:
                        download_status = "На паузе"
                    elif 'suspended' in line_lower:
                        download_status = "Приостановлено"
                    elif 'finished' in line_lower or 'completed' in line_lower:
                        download_status = "Завершено"
                    elif 'validating' in line_lower:
                        download_status = "Проверка файлов"
                    if 'download' in line_lower and ('started' in line_lower or 'progress' in line_lower):
                        download_status = "Загружается"
            except Exception as e:
                print(f"Ошибка при чтении {log_file}: {e}")
                continue
        if last_activity_time and (datetime.now() - last_activity_time).seconds > 300:
            download_status = "Неактивно"
        if not game_name:
            downloading_games = self.get_app()
            if downloading_games:
                game_name = downloading_games[0]['name']
                download_status = "Загружается" if download_status == "Неактивно" else download_status

        return download_speed, game_name, download_status

    def game_by_id(self, appid):
        try:
            acf_file = self.steam_path / "steamapps" / f"appmanifest_{appid}.acf"
            if acf_file.exists():
                with open(acf_file, 'r', encoding='utf-8') as f:
                    content = f.read()
                name_match = re.search(r'"name"\s+"([^"]+)"', content)
                if name_match:
                    return name_match.group(1)
            steamapps_path = self.steam_path / "steamapps"
            for file in steamapps_path.glob("*.acf"):
                try:
                    with open(file, 'r', encoding='utf-8') as f:
                        content = f.read()
                    if f'"appid"\t\t"{appid}"' in content:
                        name_match = re.search(r'"name"\t\t"([^"]+)"', content)
                        if name_match:
                            return name_match.group(1)
                except:
                    continue
        except:
            pass
        return f"Игра (AppID: {appid})"

    def check_downloads(self):
        network_speed = self.netcheck()
        if network_speed > 0.1:
            return True
        downloading_path = self.steam_path / "steamapps" / "downloading"
        if downloading_path.exists():
            for item in downloading_path.iterdir():
                if item.is_dir():
                    mod_time = datetime.fromtimestamp(item.stat().st_mtime)
                    time_diff = (datetime.now() - mod_time).seconds
                    if time_diff < 300:
                        return True
        if self.procheck():
            try:
                for proc in psutil.process_iter(['name', 'io_counters']):
                    if proc.info['name'] and 'steam' in proc.info['name'].lower():
                        try:
                            io_counters = proc.io_counters()
                            if io_counters.read_bytes > 0 or io_counters.write_bytes > 0:
                                time.sleep(0.5)
                                io_counters_after = proc.io_counters()
                                if io_counters_after.read_bytes > io_counters.read_bytes:
                                    return True
                        except:
                            continue
            except:
                pass
        return False

    def output(self, speed, game, status, iteration, network_speed=0):
        timestamp = datetime.now().strftime("%H:%M:%S")
        output = f"\nИтерация {iteration}"
        output += f"\nВремя: {timestamp}"
        if (game and status != "Неактивно") or self.check_downloads():
            if not game:
                game = "Неопределено"
            if status == "Неактивно":
                status = "Загружается (определяется)"
            output += f"\nИгра: {game}"
            output += f"\nСтатус: {status}"
            output += f"\nСкорость загрузки: {speed}"
        else:
            output += "\nАктивных загрузок не обнаружено"
        output += "\n"
        return output

    def start(self, inter=5, iter=5):
        print("Запуск мониторинга")
        print(f"Интервал обновления: {inter} секунд")
        print(f"Число итераций: {iter}")
        for i in range(1, iter + 1):
            try:
                speed, game, status = self.get_log()
                network_speed = self.netcheck()
                print(self.output(speed, game, status, i, network_speed))
                time.sleep(inter)
            except KeyboardInterrupt:
                print("\n\nМониторинг прерван пользователем")
                sys.exit(0)
            except Exception as e:
                print(f"\n⚠Ошибка: {e}")
                if i < iter:
                    time.sleep(inter)
        print("\nМониторинг завершен")


if __name__ == "__main__":
    tracker = Tracker()
    tracker.start()

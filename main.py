from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from bs4 import BeautifulSoup
import csv
import time
import logging
import os
import re
from datetime import datetime
import json

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('weather_crawler.log', encoding='utf-8'),
        logging.StreamHandler()
    ]
)


def get_city_codes(filename):
    """从字典文件读取城市和对应的编号"""
    city_codes = {}
    try:
        with open(filename, 'r', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if '：' in line:
                    city, code = line.split('：')
                    city_codes[city] = code
        logging.info(f"成功读取 {len(city_codes)} 个城市编码")
        return city_codes
    except Exception as e:
        logging.error(f"读取字典文件失败: {e}")
        return {}


def find_chrome_path():
    """查找Chrome浏览器的安装路径"""
    possible_paths = [
        r"D:\download\chrome-win64\chrome.exe"
    ]

    for path in possible_paths:
        if os.path.exists(path):
            logging.info(f"找到Chrome浏览器: {path}")
            return path
    return None


def load_progress(progress_file):
    """加载进度文件"""
    if os.path.exists(progress_file):
        try:
            with open(progress_file, 'r', encoding='utf-8') as f:
                progress = json.load(f)
            logging.info(f"从进度文件恢复: {progress}")
            return progress
        except Exception as e:
            logging.error(f"加载进度文件失败: {e}")
    return None


def save_progress(progress_file, city_name, city_code, year, month, completed=False):
    """保存进度到文件"""
    progress = {
        'city_name': city_name,
        'city_code': city_code,
        'year': year,
        'month': month,
        'completed': completed,
        'timestamp': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    }

    try:
        with open(progress_file, 'w', encoding='utf-8') as f:
            json.dump(progress, f, ensure_ascii=False, indent=2)
        logging.info(f"进度已保存: {progress}")
    except Exception as e:
        logging.error(f"保存进度文件失败: {e}")


def append_to_csv(weather_data, filename):
    """追加天气数据到CSV文件"""
    if not weather_data:
        logging.warning("没有数据可保存")
        return False

    # 确保目录存在
    os.makedirs('weather_data', exist_ok=True)
    filepath = os.path.join('weather_data', filename)

    fieldnames = ['city_name', 'city_code', 'date', 'year', 'month',
                  'high_temp', 'low_temp', 'weather', 'wind', 'aqi_value', 'aqi_level']

    file_exists = os.path.exists(filepath)

    try:
        with open(filepath, 'a', newline='', encoding='utf-8-sig') as csvfile:
            writer = csv.DictWriter(csvfile, fieldnames=fieldnames)

            # 如果文件不存在，写入表头
            if not file_exists:
                writer.writeheader()

            for record in weather_data:
                writer.writerow(record)

        logging.info(f"数据已追加到 {filepath}，本次添加 {len(weather_data)} 条记录")
        return True

    except Exception as e:
        logging.error(f"追加CSV文件失败: {e}")
        return False


class NationalWeatherCrawler:
    def __init__(self, chrome_path=None, headless=False):
        # 设置Chrome选项
        options = webdriver.ChromeOptions()

        if chrome_path:
            options.binary_location = chrome_path
        else:
            found_chrome_path = find_chrome_path()
            if found_chrome_path:
                options.binary_location = found_chrome_path
            else:
                raise Exception("无法找到Chrome浏览器")

        if headless:
            options.add_argument('--headless')
        options.add_argument('--no-sandbox')
        options.add_argument('--disable-dev-shm-usage')
        options.add_argument('--window-size=1920,1080')
        options.add_argument(
            '--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36')

        # 初始化WebDriver
        current_dir = os.path.dirname(os.path.abspath(__file__))
        driver_path = os.path.join(current_dir, 'chromedriver.exe')

        if not os.path.exists(driver_path):
            raise FileNotFoundError(f"ChromeDriver not found at {driver_path}")

        service = Service(executable_path=driver_path)
        self.driver = webdriver.Chrome(service=service, options=options)
        self.wait = WebDriverWait(self.driver, 20)

        # 爬取参数
        self.batch_delay = 3

    def select_year_month(self, year, month):
        """选择年份和月份 - 改进版本，处理两位数月份"""
        logging.info(f"选择年份: {year}, 月份: {month}")

        try:
            # 点击年份选择器
            year_select = self.wait.until(
                EC.element_to_be_clickable((By.ID, "js_yearVal"))
            )
            year_select.click()
            time.sleep(0.5)

            # 选择年份 - 使用更健壮的方法
            year_str = str(year)
            # 尝试多种可能的年份选择方式
            year_selectors = [
                f"//a[@dataval='{year_str}']",
                f"//a[contains(@dataval, '{year_str}')]",
                f"//a[contains(text(), '{year_str}')]"
            ]

            year_selected = False
            for selector in year_selectors:
                try:
                    year_option = self.driver.find_element(By.XPATH, selector)
                    year_option.click()
                    year_selected = True
                    break
                except Exception:
                    continue

            if not year_selected:
                logging.error(f"无法选择年份 {year}")
                return False

            time.sleep(0.5)

            # 点击月份选择器
            month_select = self.wait.until(
                EC.element_to_be_clickable((By.ID, "js_monthVal"))
            )
            month_select.click()
            time.sleep(0.5)

            # 选择月份 - 使用更健壮的方法处理两位数月份
            month_str = str(month)

            # 尝试多种可能的月份选择方式
            month_selectors = [
                f"//a[@dataval='{month_str}']",
                f"//a[@dataval='{month:02d}']",  # 尝试两位数格式
                f"//a[contains(@dataval, '{month_str}')]",
                f"//a[contains(text(), '{month}月')]",  # 尝试中文格式
                f"//a[contains(text(), '{month_str}')]"
            ]

            month_selected = False
            for selector in month_selectors:
                try:
                    month_option = self.driver.find_element(By.XPATH, selector)
                    month_option.click()
                    month_selected = True
                    break
                except Exception:
                    continue

            if not month_selected:
                # 如果所有选择器都失败，尝试获取所有月份选项并打印调试信息
                logging.warning("标准选择器失败，尝试获取所有月份选项")
                month_options = self.driver.find_elements(By.XPATH, "//div[@id='js_month']//a")
                for i, option in enumerate(month_options):
                    dataval = option.get_attribute('dataval')
                    text = option.text
                    logging.info(f"月份选项 {i + 1}: dataval='{dataval}', text='{text}'")

                # 尝试基于文本内容选择
                for option in month_options:
                    if option.text == f"{month}月" or option.text == str(month):
                        option.click()
                        month_selected = True
                        break

            if not month_selected:
                logging.error(f"无法选择月份 {month}")
                return False

            time.sleep(0.5)

            # 验证选择是否成功
            try:
                # 检查当前选择的年份和月份
                selected_year = self.driver.find_element(By.ID, "js_yearVal").text
                selected_month = self.driver.find_element(By.ID, "js_monthVal").text
                logging.info(f"当前选择: 年份={selected_year}, 月份={selected_month}")

                # 简单的验证逻辑
                if str(year) not in selected_year or str(month) not in selected_month:
                    logging.warning(f"选择验证失败: 期望 {year}年{month}月, 实际 {selected_year}{selected_month}")
            except Exception as e:
                logging.warning(f"验证选择结果时出错: {e}")

            logging.info("时间选择完成")
            return True

        except Exception as e:
            logging.error(f"选择时间失败: {e}")
            # 保存错误截图
            self.driver.save_screenshot(f"error_select_{year}_{month}.png")
            return False

    def parse_weather_data(self, city_name, city_code, year, month):
        """解析天气数据"""
        logging.info(f"开始解析 {city_name} {year}-{month} 的天气数据")

        html_content = self.driver.page_source
        soup = BeautifulSoup(html_content, 'html.parser')

        # 查找天气表格
        table = soup.find('table', class_='history-table')
        if not table:
            logging.error(f"未找到 {city_name} 的天气表格")
            return []

        rows = table.find_all('tr')[1:]  # 跳过表头
        weather_data = []

        for row in rows:
            cols = row.find_all('td')
            if len(cols) >= 6:
                try:
                    date_text = cols[0].get_text(strip=True)
                    high_temp = cols[1].get_text(strip=True).replace('°', '')
                    low_temp = cols[2].get_text(strip=True).replace('°', '')
                    weather = cols[3].get_text(strip=True)
                    wind = cols[4].get_text(strip=True)
                    aqi_info = cols[5].get_text(strip=True)

                    # 解析AQI数值和等级
                    aqi_match = re.search(r'(\d+)\s+(\S+)', aqi_info)
                    aqi_value = aqi_match.group(1) if aqi_match else ''
                    aqi_level = aqi_match.group(2) if aqi_match else ''

                    # 解析日期
                    date_match = re.search(r'(\d{4}-\d{2}-\d{2})', date_text)
                    if date_match:
                        date = date_match.group(1)

                        # 验证日期是否与请求的年份和月份匹配
                        if date.startswith(f"{year}-{month:02d}"):
                            weather_record = {
                                'city_name': city_name,
                                'city_code': city_code,
                                'date': date,
                                'year': year,
                                'month': month,
                                'high_temp': high_temp,
                                'low_temp': low_temp,
                                'weather': weather,
                                'wind': wind,
                                'aqi_value': aqi_value,
                                'aqi_level': aqi_level
                            }

                            weather_data.append(weather_record)
                        else:
                            logging.debug(f"日期不匹配: 期望 {year}-{month:02d}, 实际 {date}")

                except Exception as e:
                    logging.error(f"解析行数据失败: {e}")
                    continue

        logging.info(f"成功解析 {city_name} {year}-{month} 的 {len(weather_data)} 条天气记录")
        return weather_data

    def crawl_city_month(self, city_name, city_code, year, month, max_retries=3):
        """爬取指定城市指定月份的天气数据"""
        url = f"https://tianqi.2345.com/wea_history/{city_code}.htm"

        for attempt in range(max_retries):
            try:
                logging.info(f"尝试获取 {city_name} {year}-{month:02d} 的数据 (尝试 {attempt + 1}/{max_retries})")

                # 访问页面
                self.driver.get(url)
                time.sleep(0.5)

                # 选择年份和月份
                if not self.select_year_month(year, month):
                    logging.error(f"选择时间失败，重试 {attempt + 1}/{max_retries}")
                    continue

                # 解析天气数据
                weather_data = self.parse_weather_data(city_name, city_code, year, month)

                if weather_data:
                    logging.info(f"成功获取 {city_name} {year}-{month:02d} 的 {len(weather_data)} 条数据")
                    return weather_data
                else:
                    logging.warning(f"未解析到数据，重试 {attempt + 1}/{max_retries}")
                    self.driver.save_screenshot(f"no_data_{city_code}_{year}_{month}_{attempt}.png")

            except Exception as e:
                logging.error(f"获取 {city_name} {year}-{month:02d} 数据失败: {e}")
                self.driver.save_screenshot(f"error_{city_code}_{year}_{month}_{attempt}.png")

            # 重试前延迟
            if attempt < max_retries - 1:
                retry_delay = (attempt + 1) * 10
                logging.info(f"等待 {retry_delay} 秒后重试...")
                time.sleep(retry_delay)

        logging.error(f"获取 {city_name} {year}-{month:02d} 数据失败，已达最大重试次数")
        return []

    def crawl_with_resume(self, city_codes, start_year=2016, end_year=2024, progress_file="progress.json",
                          output_file="weather_data_all.csv"):
        """支持断点续传的爬取方法"""
        # 转换为有序列表以便索引
        city_list = list(city_codes.items())
        total_cities = len(city_list)

        # 加载进度
        progress = load_progress(progress_file)

        # 确定起始点
        if progress and not progress.get('completed', False):
            # 从上次中断的地方继续
            last_city_name = progress['city_name']
            last_city_code = progress['city_code']
            last_year = progress['year']
            last_month = progress['month']

            # 找到上次处理的城市索引
            start_city_idx = 0
            for idx, (city_name, city_code) in enumerate(city_list):
                if city_name == last_city_name and city_code == last_city_code:
                    start_city_idx = idx
                    break

            logging.info(
                f"从进度恢复: {last_city_name} {last_year}-{last_month:02d} (城市 {start_city_idx + 1}/{total_cities})")
        else:
            # 从头开始
            start_city_idx = 0
            last_year = start_year
            last_month = 1
            logging.info("开始新的爬取任务")

        # 总请求数计算
        total_requests = 0
        for city_idx in range(start_city_idx, total_cities):
            city_name, city_code = city_list[city_idx]
            for year in range(start_year, end_year + 1):
                for month in range(1, 13):
                    # 跳过已经完成的部分
                    if city_idx == start_city_idx:
                        if year < last_year or (year == last_year and month < last_month):
                            continue
                    total_requests += 1

        current_request = 0

        # 主循环
        for city_idx in range(start_city_idx, total_cities):
            city_name, city_code = city_list[city_idx]
            logging.info(f"开始爬取 {city_name} 的天气数据 ({city_idx + 1}/{total_cities})")

            for year in range(start_year, end_year + 1):
                for month in range(1, 13):
                    # 跳过已经完成的部分
                    if city_idx == start_city_idx:
                        if year < last_year or (year == last_year and month < last_month):
                            continue

                    current_request += 1
                    progress_percent = (current_request / total_requests) * 100

                    logging.info(f"进度: {progress_percent:.1f}% - 爬取 {city_name} {year}-{month:02d}")

                    # 保存进度（开始处理前）
                    save_progress(progress_file, city_name, city_code, year, month, completed=False)

                    # 爬取数据
                    monthly_data = self.crawl_city_month(city_name, city_code, year, month)

                    # 保存数据到CSV
                    if monthly_data:
                        append_to_csv(monthly_data, output_file)

                    # 更新进度（处理完成后）
                    save_progress(progress_file, city_name, city_code, year, month, completed=True)

                    # 每次请求后延迟
                    time.sleep(0.5)

            logging.info(f"完成 {city_name} 的天气数据爬取")

            # 每完成一个城市，额外休息
            if (city_idx + 1) % 3 == 0:
                logging.info(f"已完成 {city_idx + 1} 个城市，休息 {self.batch_delay} 秒...")
                time.sleep(self.batch_delay)

        # 爬取完成，删除进度文件
        if os.path.exists(progress_file):
            os.remove(progress_file)
            logging.info("爬取完成，进度文件已删除")

        logging.info("=== 所有数据爬取完成 ===")

    def display_statistics(self, output_file="weather_data_all.csv"):
        """显示统计信息"""
        filepath = os.path.join('weather_data', output_file)

        if not os.path.exists(filepath):
            logging.warning("数据文件不存在，无法显示统计信息")
            return

        try:
            with open(filepath, 'r', encoding='utf-8-sig') as csvfile:
                reader = csv.DictReader(csvfile)
                weather_data = list(reader)

            if not weather_data:
                logging.warning("没有数据可统计")
                return

            cities = set(record['city_name'] for record in weather_data)
            years = set(record['year'] for record in weather_data)

            logging.info("=== 爬取统计 ===")
            logging.info(f"城市数量: {len(cities)}")
            logging.info(f"年份范围: {min(years)}-{max(years)}")
            logging.info(f"总记录数: {len(weather_data)}")

            # 按城市统计
            city_stats = {}
            for record in weather_data:
                city = record['city_name']
                if city not in city_stats:
                    city_stats[city] = 0
                city_stats[city] += 1

            logging.info("各城市记录数:")
            for city, count in sorted(city_stats.items(), key=lambda x: x[1], reverse=True):
                logging.info(f"  {city}: {count} 条")

            # 按年份统计
            year_stats = {}
            for record in weather_data:
                year = record['year']
                if year not in year_stats:
                    year_stats[year] = 0
                year_stats[year] += 1

            logging.info("各年份记录数:")
            for year, count in sorted(year_stats.items()):
                logging.info(f"  {year}: {count} 条")

        except Exception as e:
            logging.error(f"显示统计信息失败: {e}")

    def close(self):
        """关闭浏览器"""
        if self.driver:
            self.driver.quit()


def main():
    """主函数"""
    logging.info("开始爬取全国各省会城市2016-2024年天气数据...")

    # 读取城市编码
    city_codes = get_city_codes('字典.txt')
    if not city_codes:
        logging.error("无法读取城市编码，程序退出")
        return

    # 创建爬虫实例
    crawler = None
    try:
        # 尝试自动查找Chrome路径
        chrome_path = find_chrome_path()
        if not chrome_path:
            # 如果自动查找失败，提示用户手动输入
            chrome_path = input("无法自动找到Chrome浏览器，请输入Chrome的完整路径: ").strip('"')
            if not os.path.exists(chrome_path):
                logging.error(f"指定的Chrome路径不存在: {chrome_path}")
                return

        # 询问是否使用无头模式
        headless_input = input("是否使用无头模式？(y/n，推荐n以便观察): ").strip().lower()
        headless = headless_input == 'y'

        crawler = NationalWeatherCrawler(chrome_path=chrome_path, headless=headless)

        # 开始时间
        start_time = datetime.now()
        logging.info(f"开始时间: {start_time}")

        # 使用支持断点续传的爬取方法
        crawler.crawl_with_resume(city_codes, 2016, 2024, "progress.json", "weather_data_all.csv")

        end_time = datetime.now()
        logging.info(f"结束时间: {end_time}")
        logging.info(f"总耗时: {end_time - start_time}")

        # 显示统计信息
        crawler.display_statistics("weather_data_all.csv")

    except Exception as e:
        logging.error(f"程序运行出错: {e}")
    finally:
        if crawler:
            crawler.close()

    logging.info("=== 爬取任务完成 ===")


if __name__ == "__main__":
    main()
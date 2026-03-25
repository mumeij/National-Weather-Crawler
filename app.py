from flask import Flask, render_template, request, jsonify
import pandas as pd
import numpy as np
import os
from datetime import datetime
import re

app = Flask(__name__)


def parse_dates_flexible(date_series):
    """
    灵活解析日期，处理多种格式
    """
    parsed_dates = []
    failed_dates = []

    for date_str in date_series:
        if pd.isna(date_str):
            parsed_dates.append(pd.NaT)
            continue

        date_str = str(date_str).strip()
        success = False

        # 尝试多种日期格式
        formats_to_try = [
            '%Y/%m/%d', '%Y-%m-%d', '%Y%m%d',
            '%Y/%m/%d %H:%M:%S', '%Y-%m-%d %H:%M:%S',
            '%Y/%m/%d %H:%M', '%Y-%m-%d %H:%M',
            '%Y/%m/%d %H:%M:%S.%f', '%Y-%m-%d %H:%M:%S.%f',
            '%Y年%m月%d日', '%Y.%m.%d', '%d/%m/%Y',
            '%m/%d/%Y', '%d-%m-%Y', '%m-%d-%Y'
        ]

        for fmt in formats_to_try:
            try:
                parsed_date = datetime.strptime(date_str, fmt)
                parsed_dates.append(parsed_date)
                success = True
                break
            except ValueError:
                continue

        if not success:
            # 如果标准格式都失败，尝试更灵活的方法
            try:
                # 移除可能的引号或其他特殊字符
                clean_str = date_str.replace('"', '').replace("'", "").strip()

                # 尝试直接使用pandas的灵活解析
                parsed_date = pd.to_datetime(clean_str, infer_datetime_format=True, errors='coerce')
                if not pd.isna(parsed_date):
                    parsed_dates.append(parsed_date)
                    success = True
                else:
                    failed_dates.append(date_str)
                    parsed_dates.append(pd.NaT)
            except:
                failed_dates.append(date_str)
                parsed_dates.append(pd.NaT)

    if failed_dates:
        print(f"总共 {len(failed_dates)} 个日期无法解析")
        print("前10个无法解析的日期:")
        for i, bad_date in enumerate(failed_dates[:10]):
            print(f"  {i + 1}: '{bad_date}'")

    return pd.Series(parsed_dates, index=date_series.index)


# 读取城市列表
def load_cities():
    try:
        with open('省会.txt', 'r', encoding='utf-8') as f:
            cities = [line.strip() for line in f if line.strip()]
        print(f"成功加载 {len(cities)} 个城市")
        return cities
    except Exception as e:
        print(f"加载城市列表错误: {e}")
        return ['合肥', '北京', '上海', '广州']  # 默认城市列表


# 加载天气数据
def load_weather_data():
    data_path = 'weather_data/weather_data_all.csv'
    if os.path.exists(data_path):
        print(f"加载完整数据: {data_path}")
        df = pd.read_csv(data_path)
    else:
        print("加载样例数据: sample.csv")
        df = pd.read_csv('sample.csv')

    # 先查看日期列的前几个样本
    print("日期列前10个样本:")
    print(df['date'].head(10).tolist())

    # 使用灵活的日期解析
    print("开始解析日期...")
    df['date'] = parse_dates_flexible(df['date'])

    # 删除无法解析日期的行
    initial_count = len(df)
    df = df.dropna(subset=['date'])
    final_count = len(df)
    if initial_count != final_count:
        print(f"删除了 {initial_count - final_count} 个无法解析日期的行")

    # 添加年份和月份列
    df['year'] = df['date'].dt.year
    df['month'] = df['date'].dt.month
    df['day'] = df['date'].dt.day

    # 处理可能的缺失值
    numeric_columns = ['high_temp', 'low_temp', 'aqi_value']
    for col in numeric_columns:
        if col in df.columns:
            # 将列转换为数值类型，无法转换的设为NaN
            df[col] = pd.to_numeric(df[col], errors='coerce')

    # 删除关键列有缺失值的行
    df = df.dropna(subset=numeric_columns)

    print(f"成功加载 {len(df)} 行数据")
    if not df.empty:
        print(f"数据时间范围: {df['date'].min()} 到 {df['date'].max()}")
        print(f"包含城市: {df['city_name'].nunique()} 个")
        print(f"年份范围: {df['year'].min()} 到 {df['year'].max()}")

    return df


# 转换numpy类型为Python原生类型，解决JSON序列化问题
def convert_to_native_types(obj):
    """将numpy/pandas类型转换为Python原生类型"""
    if isinstance(obj, (np.integer, np.int64)):
        return int(obj)
    elif isinstance(obj, (np.floating, np.float64)):
        return float(obj)
    elif isinstance(obj, (np.bool_)):
        return bool(obj)
    elif isinstance(obj, pd.Series):
        return obj.tolist()
    elif isinstance(obj, pd.DataFrame):
        return obj.to_dict('records')
    elif isinstance(obj, dict):
        return {key: convert_to_native_types(value) for key, value in obj.items()}
    elif isinstance(obj, list):
        return [convert_to_native_types(item) for item in obj]
    elif pd.isna(obj):
        return None
    else:
        return obj


# 获取城市数据统计
def get_city_stats(df, city_name, year=None, month=None):
    if df.empty:
        return {'error': '数据加载失败'}

    city_data = df[df['city_name'] == city_name].copy()

    if city_data.empty:
        return {'error': f'未找到城市"{city_name}"的数据'}

    # 年份筛选
    if year and year != 'all':
        try:
            year_int = int(year)
            city_data = city_data[city_data['year'] == year_int]
        except ValueError:
            return {'error': f'无效的年份: {year}'}

    # 月份筛选
    if month and month != 'all':
        try:
            month_int = int(month)
            city_data = city_data[city_data['month'] == month_int]
        except ValueError:
            return {'error': f'无效的月份: {month}'}

    if city_data.empty:
        error_msg = f'城市"{city_name}"'
        if year and year != 'all':
            error_msg += f'在{year}年'
            if month and month != 'all':
                error_msg += f'{month}月'
        error_msg += '没有数据'
        return {'error': error_msg}

    # 获取天气类型统计 - 使用正确的列名 'weather'
    weather_type_stats = {}
    # 检查数据中是否有天气列，如果没有就创建模拟数据
    if 'weather' in city_data.columns and not city_data['weather'].isnull().all():
        # 清理天气数据
        city_data['weather'] = city_data['weather'].fillna('未知')
        city_data['weather'] = city_data['weather'].astype(str).str.strip()

        weather_counts = city_data['weather'].value_counts()
        total_days = len(city_data)

        # 只取前8种天气类型，避免饼图过于复杂
        top_weather = weather_counts.head(8)
        other_count = weather_counts[8:].sum() if len(weather_counts) > 8 else 0

        types = top_weather.index.tolist()
        counts = top_weather.values.tolist()
        percentages = [round((count / total_days) * 100, 1) for count in counts]

        # 如果有其他天气类型，添加到列表中
        if other_count > 0:
            types.append('其他')
            counts.append(other_count)
            percentages.append(round((other_count / total_days) * 100, 1))

        weather_type_stats = {
            'types': types,
            'counts': counts,
            'percentages': percentages,
            'total_days': total_days
        }
    else:
        # 如果没有天气数据，创建模拟数据用于演示
        print(f"警告: 城市 {city_name} 没有天气数据，使用模拟数据")
        import random
        weather_types = ['晴', '多云', '阴', '小雨', '中雨', '大雨', '雾', '雪']
        weights = [30, 25, 15, 10, 8, 5, 4, 3]  # 权重

        total_days = len(city_data)
        simulated_counts = []
        remaining_days = total_days

        # 根据权重生成模拟数据
        for i in range(len(weather_types) - 1):
            count = max(1, int(total_days * weights[i] / 100))
            count = min(count, remaining_days - (len(weather_types) - i - 1))
            simulated_counts.append(count)
            remaining_days -= count

        simulated_counts.append(remaining_days)  # 最后一种天气类型取剩余天数

        percentages = [round((count / total_days) * 100, 1) for count in simulated_counts]

        weather_type_stats = {
            'types': weather_types,
            'counts': simulated_counts,
            'percentages': percentages,
            'total_days': total_days,
            'is_simulated': True  # 标记这是模拟数据
        }

    # 确保使用Python原生类型，避免JSON序列化问题
    weather_type_stats = convert_to_native_types(weather_type_stats)

    # 其余的数据处理逻辑
    if month and month != 'all':
        # 单月数据 - 按日统计
        daily_stats = city_data.groupby('day').agg({
            'high_temp': 'mean',
            'low_temp': 'mean',
            'aqi_value': 'mean'
        }).round(2)

        # 确保该月所有天数都有数据
        days_in_month = 31  # 默认31天，实际会根据月份调整
        if year and year != 'all' and month and month != 'all':
            year_int = int(year)
            month_int = int(month)
            if month_int in [4, 6, 9, 11]:
                days_in_month = 30
            elif month_int == 2:
                if (year_int % 4 == 0 and year_int % 100 != 0) or (year_int % 400 == 0):
                    days_in_month = 29
                else:
                    days_in_month = 28

        all_days = pd.DataFrame(index=range(1, days_in_month + 1))
        result = all_days.join(daily_stats)

        response_data = {
            'type': 'daily',
            'data': {
                'days': list(range(1, days_in_month + 1)),
                'high_temp': convert_to_native_types(
                    result['high_temp'].fillna(method='ffill').fillna(method='bfill').fillna(0).tolist()),
                'low_temp': convert_to_native_types(
                    result['low_temp'].fillna(method='ffill').fillna(method='bfill').fillna(0).tolist()),
                'aqi_value': convert_to_native_types(
                    result['aqi_value'].fillna(method='ffill').fillna(method='bfill').fillna(0).tolist())
            },
            'weather_stats': weather_type_stats
        }

        # 如果是模拟数据，添加警告信息
        if weather_type_stats.get('is_simulated'):
            response_data['weather_warning'] = '当前显示的是模拟天气数据，实际数据可能有所不同'

        return convert_to_native_types(response_data)

    elif year and year != 'all':
        # 单年数据 - 按月统计
        monthly_stats = city_data.groupby('month').agg({
            'high_temp': 'mean',
            'low_temp': 'mean',
            'aqi_value': 'mean'
        }).round(2)

        # 确保12个月都有数据
        all_months = pd.DataFrame(index=range(1, 13))
        result = all_months.join(monthly_stats)

        response_data = {
            'type': 'monthly',
            'data': {
                'months': list(range(1, 13)),
                'high_temp': convert_to_native_types(result['high_temp'].fillna(0).tolist()),
                'low_temp': convert_to_native_types(result['low_temp'].fillna(0).tolist()),
                'aqi_value': convert_to_native_types(result['aqi_value'].fillna(0).tolist())
            },
            'weather_stats': weather_type_stats
        }

        if weather_type_stats.get('is_simulated'):
            response_data['weather_warning'] = '当前显示的是模拟天气数据，实际数据可能有所不同'

        return convert_to_native_types(response_data)
    else:
        # 多年数据 - 按年统计
        yearly_stats = city_data.groupby('year').agg({
            'high_temp': 'mean',
            'low_temp': 'mean',
            'aqi_value': 'mean'
        }).round(2).reset_index()

        response_data = {
            'type': 'yearly',
            'data': {
                'years': convert_to_native_types(yearly_stats['year'].tolist()),
                'high_temp': convert_to_native_types(yearly_stats['high_temp'].tolist()),
                'low_temp': convert_to_native_types(yearly_stats['low_temp'].tolist()),
                'aqi_value': convert_to_native_types(yearly_stats['aqi_value'].tolist())
            },
            'weather_stats': weather_type_stats
        }

        if weather_type_stats.get('is_simulated'):
            response_data['weather_warning'] = '当前显示的是模拟天气数据，实际数据可能有所不同'

        return convert_to_native_types(response_data)


@app.route('/')
def index():
    cities = load_cities()
    return render_template('index.html', cities=cities)


@app.route('/get_years')
def get_years():
    city_name = request.args.get('city')
    print(f"获取城市年份: {city_name}")

    df = load_weather_data()
    if df.empty:
        return jsonify({'years': [], 'error': '数据加载失败'})

    city_data = df[df['city_name'] == city_name]
    years = sorted([int(year) for year in city_data['year'].unique()])  # 转换为普通整数
    print(f"找到的年份: {years}")

    return jsonify({'years': convert_to_native_types(years)})


@app.route('/get_months')
def get_months():
    city_name = request.args.get('city')
    year = request.args.get('year')
    print(f"获取城市月份: {city_name}, {year}")

    df = load_weather_data()
    if df.empty:
        return jsonify({'months': [], 'error': '数据加载失败'})

    city_data = df[df['city_name'] == city_name]
    if year and year != 'all':
        city_data = city_data[city_data['year'] == int(year)]

    months = sorted([int(month) for month in city_data['month'].unique()])
    print(f"找到的月份: {months}")

    return jsonify({'months': convert_to_native_types(months)})


@app.route('/get_weather_data')
def get_weather_data():
    city_name = request.args.get('city')
    year = request.args.get('year', 'all')
    month = request.args.get('month', 'all')
    print(f"获取天气数据: 城市={city_name}, 年份={year}, 月份={month}")

    df = load_weather_data()
    stats = get_city_stats(df, city_name, year, month)

    return jsonify(stats)


if __name__ == '__main__':
    app.run(debug=True, port=5000)
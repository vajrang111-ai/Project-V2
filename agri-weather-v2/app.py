import os
import sys
import math
from datetime import datetime
from flask import Flask, request, jsonify, send_from_directory
import requests
import urllib.parse
from dotenv import load_dotenv
from twilio.rest import Client

# Reconfigure stdout to use UTF-8 (prevents crashes on Windows when printing unicode characters like Hindi/Gujarati scripts)
try:
    sys.stdout.reconfigure(encoding='utf-8')
except AttributeError:
    # Fallback for older python versions
    pass

load_dotenv()

app = Flask(__name__, static_folder='public', static_url_path='')

# Techto SMS API Key Configuration
SMS_API_KEY = os.getenv('SMS_API_KEY', '')

# Twilio SMS Configuration
TWILIO_ACCOUNT_SID = os.getenv('TWILIO_ACCOUNT_SID', '').strip()
TWILIO_AUTH_TOKEN = os.getenv('TWILIO_AUTH_TOKEN', '').strip()
TWILIO_PHONE_NUMBER = os.getenv('TWILIO_PHONE_NUMBER', '').strip()
TWILIO_PHONE_SID = os.getenv('TWILIO_PHONE_SID', '').strip()
TWILIO_MESSAGING_SERVICE_SID = os.getenv('TWILIO_MESSAGING_SERVICE_SID', '').strip()

def is_sms_api_key_configured():
    return bool(SMS_API_KEY)


# Seed Database
SEED_DATABASE = [
    {
        'name': 'Rice (Paddy)',
        'cropType': 'Grain',
        'minTemp': 20,
        'maxTemp': 38,
        'moisturePref': 'wet',
        'waterNeed': 'high',
        'soilType': 'Clayey or clay loamy',
        'description': 'Requires warm temperatures and significant water. Ideal for rainy periods or irrigated clay soil.'
    },
    {
        'name': 'Wheat',
        'cropType': 'Grain',
        'minTemp': 10,
        'maxTemp': 24,
        'moisturePref': 'moderate',
        'waterNeed': 'medium',
        'soilType': 'Loamy',
        'description': 'Prefers cool-to-moderate climates and well-drained soil. Avoid planting during heavy continuous rain.'
    },
    {
        'name': 'Corn (Maize)',
        'cropType': 'Grain',
        'minTemp': 18,
        'maxTemp': 32,
        'moisturePref': 'moderate',
        'waterNeed': 'medium',
        'soilType': 'Silt loamy or well-drained clay',
        'description': 'Thrives in warm, sunny weather with moderate rainfall. High germination rates in warm soils.'
    },
    {
        'name': 'Sorghum',
        'cropType': 'Grain',
        'minTemp': 20,
        'maxTemp': 38,
        'moisturePref': 'dry',
        'waterNeed': 'low',
        'soilType': 'All soil types, very adaptable',
        'description': 'Extremely drought-tolerant. Best choice for hot, dry weather with scarce rain forecast.'
    },
    {
        'name': 'Spinach',
        'cropType': 'Vegetable',
        'minTemp': 5,
        'maxTemp': 22,
        'moisturePref': 'moderate',
        'waterNeed': 'medium',
        'soilType': 'Sandy loamy or organic-rich',
        'description': 'A cool-season leafy green. Bolts (goes to seed) in high heat; thrives in mild, moist conditions.'
    },
    {
        'name': 'Tomato',
        'cropType': 'Vegetable',
        'minTemp': 16,
        'maxTemp': 30,
        'moisturePref': 'moderate',
        'waterNeed': 'medium',
        'soilType': 'Well-drained loamy',
        'description': 'Loves warmth and sunshine. Requires consistent moderate moisture; wet conditions can cause blight.'
    },
    {
        'name': 'Millet',
        'cropType': 'Grain',
        'minTemp': 20,
        'maxTemp': 35,
        'moisturePref': 'dry',
        'waterNeed': 'low',
        'soilType': 'Sandy or poor soils',
        'description': 'Grows rapidly with minimal water. Excellent for arid zones and short warm seasons.'
    },
    {
        'name': 'Carrot',
        'cropType': 'Vegetable',
        'minTemp': 7,
        'maxTemp': 22,
        'moisturePref': 'moderate',
        'waterNeed': 'medium',
        'soilType': 'Loose, sandy loamy',
        'description': 'Enjoys cool soils and moderate watering. Heavy clay or excessive rain can stunt root growth.'
    },
    {
        'name': 'Soybean',
        'cropType': 'Legume',
        'minTemp': 15,
        'maxTemp': 30,
        'moisturePref': 'moderate',
        'waterNeed': 'medium',
        'soilType': 'Clay loamy or sandy loamy',
        'description': 'Adapts well to moderate climates with regular, spaced rainfall. Good for soil nitrogen fixation.'
    },
    {
        'name': 'Cucumber',
        'cropType': 'Vegetable',
        'minTemp': 18,
        'maxTemp': 32,
        'moisturePref': 'wet',
        'waterNeed': 'high',
        'soilType': 'Loose, organic-rich',
        'description': 'Loves warmth and abundant moisture. Needs constant watering or high rain to keep fruits sweet.'
    }
]

# State-to-Language Detection mapping restricted strictly to top 5 Indian languages
def detect_indian_language(query, region, country):
    q = (query or '').lower()
    r = (region or '').lower()
    c = (country or '').lower()
    
    # Check if inside India
    is_india = 'india' in c or 'india' in q or any(state in q or state in r for state in [
        'andhra', 'telangana', 'tamil', 'karnataka', 'kerala', 'maharashtra', 'gujarat', 'gujrat', 
        'bengal', 'kolkata', 'odisha', 'orissa', 'punjab', 'assam', 'bihar', 'uttar pradesh', 'madhya pradesh',
        'rajasthan', 'haryana', 'himachal', 'delhi', 'chhattisgarh', 'jharkhand', 'uttarakhand', 'goa', 'kashmir',
        'up', 'mp', 'nagpur', 'mumbai', 'pune', 'chennai', 'bangalore', 'bengaluru', 'hyderabad', 'ahmedabad', 
        'amritsar', 'ludhiana', 'chandigarh', 'kochi', 'guwahati', 'patna', 'lucknow', 'jaipur', 'bhopal'
    ])
    
    if not is_india:
        return 'en'
        
    # Strictly map to top 5 Indian languages
    if any(kw in r or kw in q for kw in ['bengal', 'bengol', 'bangla', 'kolkata', 'tripura', 'agartala']):
        return 'bn' # Bengali
    elif any(kw in r or kw in q for kw in ['maharashtra', 'mumbai', 'pune', 'nagpur', 'nashik', 'thane', 'aurangabad', 'kolhapur']):
        return 'mr' # Marathi
    elif any(kw in r or kw in q for kw in ['tamil', 'chennai', 'coimbatore', 'madurai', 'trichy', 'salem', 'pondicherry']):
        return 'ta' # Tamil
    elif any(kw in r or kw in q for kw in ['andhra', 'telangana', 'hyderabad', 'visakhapatnam', 'vijayawada', 'warangal', 'tirupati']):
        return 'te' # Telugu
    else:
        return 'hi' # Default to Hindi for all other Indian states (including Gujarat, Karnataka, Punjab, etc.)

# Batch translation using free Google Translate single request endpoint
def translate_batch(texts, lang):
    if not texts or lang == 'en':
        return texts
    
    delimiter = " ||| "
    combined_text = delimiter.join(texts)
    
    try:
        url = f"https://translate.googleapis.com/translate_a/single?client=gtx&sl=en&tl={lang}&dt=t&q={urllib.parse.quote(combined_text)}"
        response = requests.get(url, timeout=15)
        response.raise_for_status()
        data = response.json()
        if data and data[0]:
            translated_combined = "".join([sentence[0] for sentence in data[0] if sentence[0]])
            translated_parts = translated_combined.split("|||")
            
            result = []
            for i, orig in enumerate(texts):
                if i < len(translated_parts):
                    result.append(translated_parts[i].strip())
                else:
                    result.append(orig)
            return result
        return texts
    except Exception as e:
        print(f"Batch translation failed for {lang}: {e}")
        return texts

# Geocoding Service
def geocode_location(query):
    if not query:
        raise ValueError("Location query cannot be empty")
        
    url = f"https://geocoding-api.open-meteo.com/v1/search?name={urllib.parse.quote(query)}&count=1&language=en&format=json"
    response = requests.get(url, timeout=10)
    response.raise_for_status()
    data = response.json()
    
    if not data.get('results'):
        raise ValueError(f"Location not found: \"{query}\"")
        
    result = data['results'][0]
    return {
        'name': result['name'],
        'latitude': result['latitude'],
        'longitude': result['longitude'],
        'country': result.get('country', 'Unknown'),
        'region': result.get('admin1', 'Unknown')
    }

# Weather Forecast Service
def get_5day_forecast(lat, lon):
    url = f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}&daily=temperature_2m_max,temperature_2m_min,precipitation_sum,weather_code,precipitation_probability_max&timezone=auto"
    response = requests.get(url, timeout=10)
    response.raise_for_status()
    data = response.json()
    
    daily = data.get('daily')
    if not daily or 'time' not in daily:
        raise ValueError("Invalid weather data structure returned")
        
    days = []
    for i in range(5):
        code = daily['weather_code'][i]
        days.append({
            'date': daily['time'][i],
            'maxTemp': daily['temperature_2m_max'][i],
            'minTemp': daily['temperature_2m_min'][i],
            'precipitation': daily['precipitation_sum'][i],
            'precipitationProbability': daily['precipitation_probability_max'][i] or 0,
            'weatherCode': code,
            'description': get_weather_description(code)
        })
        
    avg_max_temp = sum(d['maxTemp'] for d in days) / 5
    avg_min_temp = sum(d['minTemp'] for d in days) / 5
    total_precip = sum(d['precipitation'] for d in days)
    max_precip_prob = max(d['precipitationProbability'] for d in days)
    
    # Determine dominant climate type
    rain_days = sum(1 for d in days if (51 <= d['weatherCode'] <= 67) or (80 <= d['weatherCode'] <= 82) or d['weatherCode'] >= 95)
    snow_days = sum(1 for d in days if (71 <= d['weatherCode'] <= 77) or (85 <= d['weatherCode'] <= 86))
    
    if rain_days >= 2:
        climate_type = 'Wet/Rainy'
    elif snow_days >= 2:
        climate_type = 'Snowy'
    elif avg_max_temp > 30:
        climate_type = 'Hot'
    elif avg_max_temp < 10:
        climate_type = 'Cold'
    else:
        climate_type = 'Moderate/Temperate'
        
    return {
        'dailyForecasts': days,
        'summary': {
            'avgMaxTemp': round(avg_max_temp, 1),
            'avgMinTemp': round(avg_min_temp, 1),
            'totalPrecipitation': round(total_precip, 1),
            'maxPrecipitationProbability': max_precip_prob,
            'climateType': climate_type,
            'temperatureUnit': data.get('daily_units', {}).get('temperature_2m_max', '°C'),
            'precipitationUnit': data.get('daily_units', {}).get('precipitation_sum', 'mm')
        }
    }

def get_weather_description(code):
    if code == 0: return 'Clear sky'
    if code == 1: return 'Mainly clear'
    if code == 2: return 'Partly cloudy'
    if code == 3: return 'Overcast'
    if code in (45, 48): return 'Foggy'
    if 51 <= code <= 55: return 'Drizzle'
    if 56 <= code <= 57: return 'Freezing drizzle'
    if 61 <= code <= 65: return 'Rainy'
    if 66 <= code <= 67: return 'Freezing rain'
    if 71 <= code <= 75: return 'Snowy'
    if code == 77: return 'Snow grains'
    if 80 <= code <= 82: return 'Rain showers'
    if 85 <= code <= 86: return 'Snow showers'
    if 95 <= code <= 99: return 'Thunderstorms'
    return 'Unknown'

# Recommendation Engine
def get_recommendations(weather_summary):
    avg_max = weather_summary['avgMaxTemp']
    avg_min = weather_summary['avgMinTemp']
    total_precip = weather_summary['totalPrecipitation']
    climate_type = weather_summary['climateType']
    
    avg_temp = (avg_max + avg_min) / 2
    
    forecast_moisture = 'moderate'
    if total_precip >= 15 or 'Wet' in climate_type or 'Snow' in climate_type:
        forecast_moisture = 'wet'
    elif total_precip < 2.5 or 'Dry' in climate_type:
        forecast_moisture = 'dry'
        
    scored_seeds = []
    for seed in SEED_DATABASE:
        score = 100
        
        # Temp checks
        if avg_temp < seed['minTemp']:
            diff = seed['minTemp'] - avg_temp
            score -= diff * 8
        elif avg_temp > seed['maxTemp']:
            diff = avg_temp - seed['maxTemp']
            score -= diff * 8
            
        if avg_max > seed['maxTemp'] and seed['maxTemp'] <= 22:
            score -= 15
            
        # Moisture checks
        if forecast_moisture == seed['moisturePref']:
            score += 20
        elif (forecast_moisture == 'wet' and seed['moisturePref'] == 'dry') or \
             (forecast_moisture == 'dry' and seed['moisturePref'] == 'wet'):
            score -= 40
        else:
            score -= 10
            
        score = max(0, score)
        
        # Reasoning
        reason = ""
        if avg_temp < seed['minTemp']:
            reason = f"Note: The average temperature ({avg_temp:.1f}°C) is slightly cool for {seed['name']}. "
        elif avg_temp > seed['maxTemp']:
            reason = f"Note: The average temperature ({avg_temp:.1f}°C) is quite warm for {seed['name']}. "
        else:
            reason = "The temperature range is ideal for this seed. "
            
        if forecast_moisture == 'wet':
            if seed['waterNeed'] == 'high':
                reason += "Expected high rain/moisture will supply its high water needs."
            else:
                reason += "Requires well-drained soil to avoid waterlogging due to predicted rain."
        elif forecast_moisture == 'dry':
            if seed['waterNeed'] == 'low':
                reason += "Excellent choice as it is highly drought-tolerant and requires very little rain."
            else:
                reason += "Will require manual irrigation due to minimal forecast rainfall."
        else:
            reason += "Moderate forecast moisture is perfect for establishment."
            
        scored_seeds.append({
            'name': seed['name'],
            'cropType': seed['cropType'],
            'optimalRange': f"{seed['minTemp']}°C - {seed['maxTemp']}°C",
            'waterNeed': seed['waterNeed'],
            'soilType': seed['soilType'],
            'standardDescription': seed['description'],
            'suitabilityReason': reason,
            'matchScore': int(round(score))
        })
        
    scored_seeds.sort(key=lambda s: s['matchScore'], reverse=True)
    return scored_seeds[:3]

# SMS Carrier Service (using Twilio API, Techto API, or Mock outbox)
def send_message(to, body):
    # Auto-format 10-digit Indian numbers to E.164
    to_formatted = to.strip()
    if not to_formatted.startswith('+'):
        if len(to_formatted) == 10 and to_formatted.isdigit():
            to_formatted = f"+91{to_formatted}"
        elif len(to_formatted) == 12 and to_formatted.startswith('91') and to_formatted.isdigit():
            to_formatted = f"+{to_formatted}"

    # 1. Prioritize Twilio Carrier if configured
    if TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN:
        try:
            client = Client(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)
            
            kwargs = {
                "body": body,
                "to": to_formatted
            }
            if TWILIO_MESSAGING_SERVICE_SID:
                kwargs["messaging_service_sid"] = TWILIO_MESSAGING_SERVICE_SID
            else:
                kwargs["from_"] = TWILIO_PHONE_NUMBER
                
            message = client.messages.create(**kwargs)
            message_id = message.sid
            print(f"Twilio SMS successfully sent! Message SID: {message_id}")
            return {
                'status': 'sent',
                'carrier': 'twilio',
                'messageId': message_id,
                'to': to_formatted,
                'body': body
            }
        except Exception as e:
            print(f"Twilio SMS delivery failed, falling back to mock mode. Error: {str(e)}")
            log_mock_message(to_formatted, body)
            return {
                'status': 'mock_sent_fallback',
                'carrier': 'mock',
                'error': str(e),
                'message': body
            }

    # 2. Fallback to Techto Networks API if configured
    if is_sms_api_key_configured():
        try:
            headers = {
                "Authorization": f"Bearer {SMS_API_KEY}",
                "Content-Type": "application/json"
            }
            payload = {
                "to": to_formatted,
                "from": "TECHTO",
                "body": body
            }
            print(f"Sending Techto Networks SMS request to {to_formatted}...")
            response = requests.post(
                "https://api.techtonetworks.com/v1/messages",
                json=payload,
                headers=headers,
                timeout=15
            )
            response.raise_for_status()
            data = response.json()
            message_id = data.get('message_id', 'unknown')
            print(f"SMS successfully sent! Message ID: {message_id}")
            return {
                'status': 'sent',
                'carrier': 'techto',
                'messageId': message_id
            }
        except Exception as e:
            print(f"Techto Networks SMS delivery failed, falling back to mock mode. Error: {str(e)}")
            log_mock_message(to_formatted, body)
            return {
                'status': 'mock_sent_fallback',
                'carrier': 'mock',
                'error': str(e),
                'message': body
            }
    else:
        # 3. Mock fallback
        log_mock_message(to_formatted, body)
        return {
            'status': 'mock_sent',
            'carrier': 'mock',
            'message': body
        }

def log_mock_message(to, body):
    print('\n=================== MOCK CARRIER OUTBOX ===================')
    print(f"To:      {to}")
    print(f"Date:    {datetime.now().isoformat()}")
    print('-----------------------------------------------------------')
    try:
        print(body)
    except UnicodeEncodeError:
        print(body.encode('ascii', errors='replace').decode('ascii'))
    print('===========================================================\n')

# Routes
@app.route('/')
def index():
    return send_from_directory(app.static_folder, 'index.html')

@app.route('/api/recommend', methods=['POST'])
def recommend():
    data = request.get_json() or {}
    location = data.get('location')
    phone_number = data.get('phoneNumber')
    
    if not location:
        return jsonify({'error': 'Location is required'}), 400
    if not phone_number:
        return jsonify({'error': 'Phone number is required'}), 400
        
    try:
        # 1. Geocode
        region = ''
        country = ''
        if isinstance(location, str):
            print(f"Geocoding location: {location}")
            geo = geocode_location(location)
            lat = geo['latitude']
            lon = geo['longitude']
            resolved_name = f"{geo['name']}, {geo['region']}, {geo['country']}"
            region = geo['region']
            country = geo['country']
        elif isinstance(location, dict) and isinstance(location.get('latitude'), (int, float)) and isinstance(location.get('longitude'), (int, float)):
            lat = location['latitude']
            lon = location['longitude']
            resolved_name = location.get('name', f"Lat: {lat:.4f}, Lon: {lon:.4f}")
            region = location.get('region', '')
            country = location.get('country', '')
        else:
            return jsonify({'error': 'Invalid location format'}), 400
            
        # Determine language (One of 5 Indian languages, or English)
        query_str = (location if isinstance(location, str) else '').lower()
        region_str = region.lower()
        country_str = country.lower()
        
        lang = detect_indian_language(query_str, region_str, country_str)

        # 2. Forecast
        print(f"Fetching weather forecast for {resolved_name} ({lat}, {lon})")
        weather_data = get_5day_forecast(lat, lon)
        summary = weather_data['summary']
        daily_forecasts = weather_data['dailyForecasts']
        
        # 3. Recommendations
        print(f"Generating agricultural matches... Language detected: {lang}")
        recommendations = get_recommendations(summary)
        
        # Batch translation preparation
        texts_to_translate = []
        
        # Climate type (index 0)
        texts_to_translate.append(summary['climateType'])
        
        # Daily forecast descriptions (index 1 to 5)
        for d in daily_forecasts:
            texts_to_translate.append(d['description'])
            
        # Seed fields (index 6 to 26)
        for rec in recommendations:
            texts_to_translate.append(rec['name'])
            texts_to_translate.append(rec['cropType'])
            texts_to_translate.append(rec['optimalRange'])
            texts_to_translate.append(rec['waterNeed'])
            texts_to_translate.append(rec['soilType'])
            texts_to_translate.append(rec['standardDescription'])
            texts_to_translate.append(rec['suitabilityReason'])
            
        # SMS Static labels (index 27 to 36)
        static_labels = [
            "[AgriWeather Info]", "Forecast", "Avg max temp", "min", 
            "Total Rain", "climate", "Top Seed Recommendations", 
            "Match", "Soil", "Advice"
        ]
        texts_to_translate.extend(static_labels)
        
        # Execute batch translation in ONE single request
        translated_texts = translate_batch(texts_to_translate, lang)
        
        idx = 0
        translated_summary_climate = translated_texts[idx]
        idx += 1
        
        translated_summary = {
            'avgMaxTemp': summary['avgMaxTemp'],
            'avgMinTemp': summary['avgMinTemp'],
            'totalPrecipitation': summary['totalPrecipitation'],
            'maxPrecipitationProbability': summary['maxPrecipitationProbability'],
            'climateType': translated_summary_climate,
            'temperatureUnit': summary['temperatureUnit'],
            'precipitationUnit': summary['precipitationUnit']
        }
        
        translated_forecasts = []
        for d in daily_forecasts:
            translated_forecasts.append({
                'date': d['date'],
                'maxTemp': d['maxTemp'],
                'minTemp': d['minTemp'],
                'precipitation': d['precipitation'],
                'precipitationProbability': d['precipitationProbability'],
                'weatherCode': d['weatherCode'],
                'description': translated_texts[idx]
            })
            idx += 1
            
        translated_recs = []
        for rec in recommendations:
            translated_recs.append({
                'name': translated_texts[idx],
                'cropType': translated_texts[idx+1],
                'optimalRange': translated_texts[idx+2],
                'waterNeed': translated_texts[idx+3],
                'soilType': translated_texts[idx+4],
                'standardDescription': translated_texts[idx+5],
                'suitabilityReason': translated_texts[idx+6],
                'matchScore': rec['matchScore']
            })
            idx += 7
            
        # Extract SMS labels
        title_lbl = translated_texts[idx]
        forecast_lbl = translated_texts[idx+1]
        avg_max_lbl = translated_texts[idx+2]
        min_lbl = translated_texts[idx+3]
        rain_lbl = translated_texts[idx+4]
        climate_lbl = translated_texts[idx+5]
        seeds_lbl = translated_texts[idx+6]
        match_lbl = translated_texts[idx+7]
        soil_lbl = translated_texts[idx+8]
        advice_lbl = translated_texts[idx+9]

        # Compose a trial-compliant single-segment SMS body (160 chars for ASCII, 70 chars for Unicode)
        city_short = resolved_name.split(',')[0]
        seeds_list = [rec['name'] for rec in translated_recs]
        seeds_short = ", ".join(seeds_list)
        
        # Avoid double brackets since title_lbl already has them
        prefix = title_lbl if title_lbl.startswith('[') else f"[{title_lbl}]"
        
        # Check if Unicode is used and set appropriate single-segment bounds
        is_ascii = all(ord(c) < 128 for c in (prefix + city_short + seeds_short))
        limit = 160 if is_ascii else 70
        
        # Layer 1: Standard layout
        sms_body = f"{prefix} {city_short}: max {translated_summary['avgMaxTemp']}{translated_summary['temperatureUnit']}, rain {translated_summary['totalPrecipitation']}{translated_summary['precipitationUnit']}. Seeds: {seeds_short}"
        
        # Layer 2: Shorten label headers if over limit
        if len(sms_body) > limit:
            short_prefix = prefix.replace(" Info", "").replace(" Info]", "]")
            sms_body = f"{short_prefix} {city_short}: {translated_summary['avgMaxTemp']}{translated_summary['temperatureUnit']}, {translated_summary['totalPrecipitation']}{translated_summary['precipitationUnit']}. {seeds_short}"
            
        # Layer 3: Drop 3rd crop seed if still over limit
        if len(sms_body) > limit and len(seeds_list) >= 3:
            seeds_short_2 = ", ".join(seeds_list[:2])
            sms_body = f"{short_prefix} {city_short}: {translated_summary['avgMaxTemp']}{translated_summary['temperatureUnit']}, {translated_summary['totalPrecipitation']}{translated_summary['precipitationUnit']}. {seeds_short_2}"
            
        # Layer 4: Drop 2nd crop seed if still over limit
        if len(sms_body) > limit and len(seeds_list) >= 2:
            seeds_short_1 = seeds_list[0]
            sms_body = f"{short_prefix} {city_short}: {translated_summary['avgMaxTemp']}{translated_summary['temperatureUnit']}, {translated_summary['totalPrecipitation']}{translated_summary['precipitationUnit']}. {seeds_short_1}"

        # Layer 5: Fallback hard truncation
        if len(sms_body) > limit:
            sms_body = sms_body[:limit]
        
        # 5. Broadcast message
        print(f"Broadcasting SMS to {phone_number}...")
        carrier_result = send_message(phone_number, sms_body)
        
        return jsonify({
            'success': True,
            'location': {
                'query': location if isinstance(location, str) else None,
                'resolvedName': resolved_name,
                'latitude': lat,
                'longitude': lon,
                'language': lang
            },
            'weatherSummary': translated_summary,
            'forecast': translated_forecasts,
            'recommendations': translated_recs,
            'carrierResult': carrier_result
        })
        
    except Exception as e:
        print(f"Error handling recommendation request: {str(e)}")
        return jsonify({
            'success': False,
            'error': str(e)
        }), 500

if __name__ == '__main__':
    port = int(os.getenv('PORT', 3000))
    print(f"===========================================================")
    print(f"AgriWeather Flask API running at http://localhost:{port}")
    print(f"===========================================================")
    app.run(host='0.0.0.0', port=port, debug=True)

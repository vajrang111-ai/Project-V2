package com.agriweather.app

import android.Manifest
import android.content.pm.PackageManager
import android.os.Bundle
import android.telephony.SmsManager
import android.widget.Button
import android.widget.EditText
import android.widget.TextView
import android.widget.Toast
import androidx.appcompat.app.AppCompatActivity
import androidx.core.app.ActivityCompat
import androidx.core.content.ContextCompat
import org.json.JSONArray
import org.json.JSONObject
import java.io.BufferedReader
import java.io.InputStreamReader
import java.io.OutputStreamWriter
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder
import kotlin.concurrent.thread

class MainActivity : AppCompatActivity() {

    private lateinit var etLocation: EditText
    private lateinit var etPhone: EditText
    private lateinit var etApiKey: EditText
    private lateinit var btnGetForecast: Button
    private lateinit var tvOutput: TextView

    private val smsPermissionCode = 101

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)

        etLocation = findViewById(R.id.etLocation)
        etPhone = findViewById(R.id.etPhone)
        etApiKey = findViewById(R.id.etApiKey)
        btnGetForecast = findViewById(R.id.btnGetForecast)
        tvOutput = findViewById(R.id.tvOutput)

        btnGetForecast.setOnClickListener {
            val location = etLocation.text.toString().trim()
            val phone = etPhone.text.toString().trim()
            val apiKey = etApiKey.text.toString().trim()

            if (location.isEmpty() || phone.isEmpty()) {
                Toast.makeText(this, "Please enter location and phone number", Toast.LENGTH_SHORT).show()
                return@setOnClickListener
            }

            // Check and request SMS permission if no API key is specified (using local device carrier)
            if (apiKey.isEmpty() && ContextCompat.checkSelfPermission(this, Manifest.permission.SEND_SMS) != PackageManager.PERMISSION_GRANTED) {
                ActivityCompat.requestPermissions(this, arrayOf(Manifest.permission.SEND_SMS), smsPermissionCode)
            } else {
                startWorkflow(location, phone, apiKey)
            }
        }
    }

    private fun startWorkflow(location: String, phone: String, apiKey: String) {
        tvOutput.text = "Fetching data & translating..."
        btnGetForecast.isEnabled = false

        thread {
            try {
                // 1. Geocode Location
                val geoUrl = "https://geocoding-api.open-meteo.com/v1/search?name=${URLEncoder.encode(location, "UTF-8")}&count=1&language=en&format=json"
                val geoRes = httpGet(geoUrl) ?: throw Exception("Geocoding failed")
                val geoObj = JSONObject(geoRes)
                val results = geoObj.optJSONArray("results") ?: throw Exception("Location not found")
                val firstGeo = results.getJSONObject(0)
                
                val resolvedName = "${firstGeo.getString("name")}, ${firstGeo.optString("admin1")}, ${firstGeo.getString("country")}"
                val lat = firstGeo.getDouble("latitude")
                val lon = firstGeo.getDouble("longitude")
                val region = firstGeo.optString("admin1")
                val country = firstGeo.optString("country")

                // Determine language (restricted to top 5 Indian languages)
                val lang = detectIndianLanguage(location, region, country)

                // 2. Fetch Weather Forecast
                val weatherUrl = "https://api.open-meteo.com/v1/forecast?latitude=$lat&longitude=$lon&daily=temperature_2m_max,temperature_2m_min,precipitation_sum,weather_code,precipitation_probability_max&timezone=auto"
                val weatherRes = httpGet(weatherUrl) ?: throw Exception("Weather fetch failed")
                val weatherObj = JSONObject(weatherRes)
                val daily = weatherObj.getJSONObject("daily")
                val maxTemps = daily.getJSONArray("temperature_2m_max")
                val minTemps = daily.getJSONArray("temperature_2m_min")
                val precipSums = daily.getJSONArray("precipitation_sum")
                val weatherCodes = daily.getJSONArray("weather_code")

                // Process weather summary
                var sumMax = 0.0
                var sumMin = 0.0
                var totalPrecip = 0.0
                var rainDays = 0
                var snowDays = 0

                for (i in 0 until 5) {
                    sumMax += maxTemps.getDouble(i)
                    sumMin += minTemps.getDouble(i)
                    val p = precipSums.getDouble(i)
                    totalPrecip += p
                    val code = weatherCodes.getInt(i)
                    if ((code in 51..67) || (code in 80..82) || code >= 95) rainDays++
                    if ((code in 71..77) || (code in 85..86)) snowDays++
                }

                val avgMax = sumMax / 5
                val avgMin = sumMin / 5
                val avgTemp = (avgMax + avgMin) / 2
                
                val climateType = when {
                    rainDays >= 2 -> "Wet/Rainy"
                    snowDays >= 2 -> "Snowy"
                    avgMax > 30 -> "Hot"
                    avgMax < 10 -> "Cold"
                    else -> "Moderate/Temperate"
                }

                // 3. Score Seed Recommendations
                val recommendations = getRecommendations(avgMax, avgMin, totalPrecip, climateType)

                // 4. Batch Translate Output
                val textsToTranslate = mutableListOf<String>()
                textsToTranslate.add(climateType) // index 0
                recommendations.forEach {
                    textsToTranslate.add(it.name)
                    textsToTranslate.add(it.cropType)
                    textsToTranslate.add(it.optimalRange)
                    textsToTranslate.add(it.waterNeed)
                    textsToTranslate.add(it.soilType)
                    textsToTranslate.add(it.standardDescription)
                    textsToTranslate.add(it.suitabilityReason)
                }
                
                // Static SMS Labels
                val staticLabels = listOf(
                    "[AgriWeather Info]", "Forecast", "Avg max temp", "min",
                    "Total Rain", "climate", "Top Seed Recommendations",
                    "Match", "Soil", "Advice"
                )
                textsToTranslate.addAll(staticLabels)

                val translated = translateBatch(textsToTranslate, lang)

                // Re-map translated values
                var idx = 0
                val transClimate = translated[idx++]
                val transRecs = recommendations.map {
                    SeedRec(
                        name = translated[idx++],
                        cropType = translated[idx++],
                        optimalRange = translated[idx++],
                        waterNeed = translated[idx++],
                        soilType = translated[idx++],
                        standardDescription = translated[idx++],
                        suitabilityReason = translated[idx++],
                        matchScore = it.matchScore
                    )
                }

                val titleLbl = translated[idx++]
                val forecastLbl = translated[idx++]
                val avgMaxLbl = translated[idx++]
                val minLbl = translated[idx++]
                val rainLbl = translated[idx++]
                val climateLbl = translated[idx++]
                val seedsLbl = translated[idx++]
                val matchLbl = translated[idx++]
                val soilLbl = translated[idx++]
                val adviceLbl = translated[idx++]

                // Format SMS Body
                val smsHeader = "$titleLbl: $resolvedName\n"
                val smsForecast = "$forecastLbl: $avgMaxLbl ${String.format("%.1f", avgMax)}°C, $minLbl ${String.format("%.1f", avgMin)}°C. $rainLbl: ${String.format("%.1f", totalPrecip)}mm. $climateLbl: $transClimate.\n"
                var smsSeeds = "$seedsLbl:\n"
                transRecs.forEachIndexed { i, rec ->
                    smsSeeds += "${i + 1}. ${rec.name} (${rec.matchScore}% $matchLbl)\n - $soilLbl: ${rec.soilType}\n - $adviceLbl: ${rec.suitabilityReason}\n"
                }
                val fullSmsBody = (smsHeader + smsForecast + "\n" + smsSeeds).trim()

                // 5. Send Broadcast
                val statusMessage = if (apiKey.isNotEmpty()) {
                    if (apiKey.startsWith("AC") || apiKey.contains(":")) {
                        // Twilio Mode: parse "AccountSid:AuthToken" from input
                        val parts = apiKey.split(":")
                        if (parts.size == 2) {
                            sendTwilioSms(phone, parts[0].trim(), parts[1].trim(), "+14244876674", fullSmsBody)
                        } else {
                            "Invalid Twilio Key format. Use: AccountSid:AuthToken"
                        }
                    } else {
                        // Send via Techto Networks API
                        sendTechtoSms(phone, apiKey, fullSmsBody)
                    }
                } else {
                    // Send via local Device SIM card
                    sendNativeSms(phone, fullSmsBody)
                }

                // Update UI on Main Thread
                runOnUiThread {
                    btnGetForecast.isEnabled = true
                    tvOutput.text = "STATUS: $statusMessage\n\n=== RECIPIENT ===\n$phone\n\n=== SMS CONTENT ===\n$fullSmsBody"
                }

            } catch (e: Exception) {
                runOnUiThread {
                    btnGetForecast.isEnabled = true
                    tvOutput.text = "Error occurred: ${e.message}"
                }
            }
        }
    }

    // Geolocation mapping restricted strictly to top 5 Indian languages
    private fun detectIndianLanguage(query: String, region: String, country: String): String {
        val q = query.lowercase()
        val r = region.lowercase()
        val c = country.lowercase()

        val statesList = listOf(
            "andhra", "telangana", "tamil", "karnataka", "kerala", "maharashtra", "gujarat", "gujrat", 
            "bengal", "kolkata", "odisha", "orissa", "punjab", "assam", "bihar", "uttar pradesh", "madhya pradesh",
            "rajasthan", "haryana", "himachal", "delhi", "chhattisgarh", "jharkhand", "uttarakhand", "goa", "kashmir",
            "sikkim", "darjeeling"
        )
        val isIndia = c.contains("india") || q.contains("india") || statesList.any { q.contains(it) || r.contains(it) }
        if (!isIndia) return "en"

        return when {
            listOf("bengal", "bengol", "bangla", "kolkata", "tripura", "agartala").any { q.contains(it) || r.contains(it) } -> "bn"
            listOf("maharashtra", "mumbai", "pune", "nagpur", "nashik", "thane", "aurangabad", "kolhapur").any { q.contains(it) || r.contains(it) } -> "mr"
            listOf("tamil", "chennai", "coimbatore", "madurai", "pondicherry").any { q.contains(it) || r.contains(it) } -> "ta"
            listOf("andhra", "telangana", "hyderabad", "visakhapatnam", "vijayawada").any { q.contains(it) || r.contains(it) } -> "te"
            else -> "hi" // Hindi default for other states of India (Gujarat, Punjab, UP, MP, Karnataka, Goa, Kashmir, etc.)
        }
    }

    // HTTP GET Helper
    private fun httpGet(urlString: String): String? {
        return try {
            val url = URL(urlString)
            val conn = url.openConnection() as HttpURLConnection
            conn.requestMethod = "GET"
            conn.connectTimeout = 10000
            conn.readTimeout = 10000
            val reader = BufferedReader(InputStreamReader(conn.inputStream, "UTF-8"))
            val response = StringBuilder()
            var line: String?
            while (reader.readLine().also { line = it } != null) {
                response.append(line)
            }
            reader.close()
            response.toString()
        } catch (e: Exception) {
            null
        }
    }

    // Google Translate Batch translator
    private fun translateBatch(texts: List<String>, lang: String): List<String> {
        if (texts.isEmpty() || lang == "en") return texts
        val delimiter = " ||| "
        val combinedText = texts.joinToString(delimiter)
        try {
            val encoded = URLEncoder.encode(combinedText, "UTF-8")
            val urlString = "https://translate.googleapis.com/translate_a/single?client=gtx&sl=en&tl=$lang&dt=t&q=$encoded"
            val res = httpGet(urlString) ?: return texts
            val rootArray = JSONArray(res)
            if (rootArray.length() > 0) {
                val sentences = rootArray.getJSONArray(0)
                val transBuilder = StringBuilder()
                for (i in 0 until sentences.length()) {
                    transBuilder.append(sentences.getJSONArray(i).getString(0))
                }
                val translatedCombined = transBuilder.toString()
                val parts = translatedCombined.split("|||")
                return texts.mapIndexed { index, original ->
                    if (index < parts.size) parts[index].trim() else original
                }
            }
            return texts
        } catch (e: Exception) {
            return texts
        }
    }

    // Techto Networks API SMS Sender
    private fun sendTechtoSms(to: String, apiKey: String, body: String): String {
        return try {
            val url = URL("https://api.techtonetworks.com/v1/messages")
            val conn = url.openConnection() as HttpURLConnection
            conn.requestMethod = "POST"
            conn.setRequestProperty("Authorization", "Bearer $apiKey")
            conn.setRequestProperty("Content-Type", "application/json")
            conn.doOutput = true
            conn.connectTimeout = 15000
            conn.readTimeout = 15000

            val payload = JSONObject()
            payload.put("to", to)
            payload.put("from", "TECHTO")
            payload.put("body", body)

            val writer = OutputStreamWriter(conn.outputStream)
            writer.write(payload.toString())
            writer.flush()
            writer.close()

            val responseCode = conn.responseCode
            if (responseCode in 200..299) {
                val reader = BufferedReader(InputStreamReader(conn.inputStream))
                val res = reader.readText()
                val obj = JSONObject(res)
                "Techto SMS Sent! ID: ${obj.optString("message_id", "Success")}"
            } else {
                val reader = BufferedReader(InputStreamReader(conn.errorStream))
                throw Exception("HTTP $responseCode: ${reader.readText()}")
            }
        } catch (e: Exception) {
            "Techto API Failed: ${e.message}"
        }
    }

    // Native Device SIM SMS Sender (SmsManager)
    private fun sendNativeSms(to: String, body: String): String {
        return try {
            val smsManager = SmsManager.getDefault()
            val parts = smsManager.divideMessage(body)
            smsManager.sendMultipartTextMessage(to, null, parts, null, null)
            "Device SMS Sent autonomously via SIM Card!"
        } catch (e: Exception) {
            "Native SMS Failed: ${e.message}"
        }
    }

    // Twilio REST API SMS Sender
    private fun sendTwilioSms(to: String, accountSid: String, authToken: String, fromNumber: String, body: String): String {
        return try {
            val url = URL("https://api.twilio.com/2010-04-01/Accounts/$accountSid/Messages.json")
            val conn = url.openConnection() as HttpURLConnection
            conn.requestMethod = "POST"
            
            // Basic Auth Header encoding
            val authString = "$accountSid:$authToken"
            val authBase64 = android.util.Base64.encodeToString(authString.toByteArray(), android.util.Base64.NO_WRAP)
            conn.setRequestProperty("Authorization", "Basic $authBase64")
            conn.setRequestProperty("Content-Type", "application/x-www-form-urlencoded")
            conn.doOutput = true
            conn.connectTimeout = 15000
            conn.readTimeout = 15000

            val payload = "From=" + URLEncoder.encode(fromNumber, "UTF-8") +
                    "&To=" + URLEncoder.encode(to, "UTF-8") +
                    "&Body=" + URLEncoder.encode(body, "UTF-8")

            val writer = OutputStreamWriter(conn.outputStream)
            writer.write(payload)
            writer.flush()
            writer.close()

            val responseCode = conn.responseCode
            if (responseCode in 200..299) {
                val reader = BufferedReader(InputStreamReader(conn.inputStream))
                val res = reader.readText()
                val obj = JSONObject(res)
                "Twilio SMS Sent! SID: ${obj.optString("sid", "Success")}"
            } else {
                val reader = BufferedReader(InputStreamReader(conn.errorStream))
                throw Exception("HTTP $responseCode: ${reader.readText()}")
            }
        } catch (e: Exception) {
            "Twilio API Failed: ${e.message}"
        }
    }

    // Crop Suitability recommendation scoring logic (matches Python/JS rules)
    private fun getRecommendations(avgMax: Double, avgMin: Double, totalPrecip: Double, climate: String): List<SeedRec> {
        val avgTemp = (avgMax + avgMin) / 2
        val moisture = when {
            totalPrecip >= 15 || climate.contains("Wet") || climate.contains("Snow") -> "wet"
            totalPrecip < 2.5 || climate.contains("Dry") -> "dry"
            else -> "moderate"
        }

        val scored = seedsDB.map { seed ->
            var score = 100
            if (avgTemp < seed.minTemp) {
                score -= ((seed.minTemp - avgTemp) * 8).toInt()
            } else if (avgTemp > seed.maxTemp) {
                score -= ((avgTemp - seed.maxTemp) * 8).toInt()
            }

            if (avgMax > seed.maxTemp && seed.maxTemp <= 22) {
                score -= 15
            }

            if (moisture == seed.moisturePref) {
                score += 20
            } else if ((moisture == "wet" && seed.moisturePref == "dry") || (moisture == "dry" && seed.moisturePref == "wet")) {
                score -= 40
            } else {
                score -= 10
            }
            score = score.coerceAtLeast(0)

            var reason = if (avgTemp < seed.minTemp) {
                "Note: The average temperature (${String.format("%.1f", avgTemp)}°C) is slightly cool for ${seed.name}. "
            } else if (avgTemp > seed.maxTemp) {
                "Note: The average temperature (${String.format("%.1f", avgTemp)}°C) is quite warm for ${seed.name}. "
            } else {
                "The temperature range is ideal for this seed. "
            }

            reason += when (moisture) {
                "wet" -> if (seed.waterNeed == "high") "Expected high rain/moisture will supply its high water needs." else "Requires well-drained soil to avoid waterlogging due to predicted rain."
                "dry" -> if (seed.waterNeed == "low") "Excellent choice as it is highly drought-tolerant and requires very little rain." else "Will require manual irrigation due to minimal forecast rainfall."
                else -> "Moderate forecast moisture is perfect for establishment."
            }

            SeedRec(
                name = seed.name,
                cropType = seed.cropType,
                optimalRange = "${seed.minTemp}°C - ${seed.maxTemp}°C",
                waterNeed = seed.waterNeed,
                soilType = seed.soilType,
                standardDescription = seed.description,
                suitabilityReason = reason,
                matchScore = score
            )
        }

        return scored.sortedByDescending { it.matchScore }.take(3)
    }

    // Seed definitions matching original DB
    private val seedsDB = listOf(
        SeedDef("Rice (Paddy)", "Grain", 20, 38, "wet", "high", "Clayey or clay loamy", "Requires warm temperatures and significant water. Ideal for rainy periods or irrigated clay soil."),
        SeedDef("Wheat", "Grain", 10, 24, "moderate", "medium", "Loamy", "Prefers cool-to-moderate climates and well-drained soil. Avoid planting during heavy continuous rain."),
        SeedDef("Corn (Maize)", "Grain", 18, 32, "moderate", "medium", "Silt loamy or well-drained clay", "Thrives in warm, sunny weather with moderate rainfall. High germination rates in warm soils."),
        SeedDef("Sorghum", "Grain", 20, 38, "dry", "low", "All soil types, very adaptable", "Extremely drought-tolerant. Best choice for hot, dry weather with scarce rain forecast."),
        SeedDef("Spinach", "Vegetable", 5, 22, "moderate", "medium", "Sandy loamy or organic-rich", "A cool-season leafy green. Bolts (goes to seed) in high heat; thrives in mild, moist conditions."),
        SeedDef("Tomato", "Vegetable", 16, 30, "moderate", "medium", "Well-drained loamy", "Loves warmth and sunshine. Requires consistent moderate moisture; wet conditions can cause blight."),
        SeedDef("Millet", "Grain", 20, 35, "dry", "low", "Sandy or poor soils", "Grows rapidly with minimal water. Excellent for arid zones and short warm seasons."),
        SeedDef("Carrot", "Vegetable", 7, 22, "moderate", "medium", "Loose, sandy loamy", "Enjoys cool soils and moderate watering. Heavy clay or excessive rain can stunt root growth."),
        SeedDef("Soybean", "Legume", 15, 30, "moderate", "medium", "Clay loamy or sandy loamy", "Adapts well to moderate climates with regular, spaced rainfall. Good for soil nitrogen fixation."),
        SeedDef("Cucumber", "Vegetable", 18, 32, "wet", "high", "Loose, organic-rich", "Loves warmth and abundant moisture. Needs constant watering or high rain to keep fruits sweet.")
    )

    data class SeedDef(val name: String, val cropType: String, val minTemp: Int, val maxTemp: Int, val moisturePref: String, val waterNeed: String, val soilType: String, val description: String)
    data class SeedRec(val name: String, val cropType: String, val optimalRange: String, val waterNeed: String, val soilType: String, val standardDescription: String, val suitabilityReason: String, val matchScore: Int)
}

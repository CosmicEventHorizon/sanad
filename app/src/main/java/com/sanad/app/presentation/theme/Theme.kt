package com.sanad.app.presentation.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.Shapes
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.ui.unit.dp
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp

val SanadTeal = Color(0xFF146F63)
val SanadTealBright = Color(0xFF14A090)
val DeepIndigo = Color(0xFF243B67)
val WarmAmber = Color(0xFFF2A93B)
val Ink = Color(0xFF262D29)
val Mist = Color(0xFFF4F7F5)
val Line = Color(0xFFDEE4E0)

private val LightColors = lightColorScheme(
    primary = SanadTeal,
    onPrimary = Color.White,
    primaryContainer = Color(0xFFECF3F0),
    onPrimaryContainer = Color(0xFF074D45),
    secondary = DeepIndigo,
    secondaryContainer = Color(0xFFDDE6FB),
    tertiary = WarmAmber,
    background = Color.White,
    surface = Color.White,
    surfaceVariant = Mist,
    outline = Line,
    outlineVariant = Line,
    onBackground = Ink,
    onSurface = Ink,
    onSurfaceVariant = Color(0xFF6D7872),
    error = Color(0xFFBA1A1A),
)

private val DarkColors = darkColorScheme(primary = Color(0xFF7DDBCD), secondary = Color(0xFFB7C8F4))

private val SanadTypography = Typography(
    displaySmall = TextStyle(fontFamily = FontFamily.SansSerif, fontWeight = FontWeight.Normal, fontSize = 30.sp, lineHeight = 38.sp),
    headlineMedium = TextStyle(fontFamily = FontFamily.SansSerif, fontWeight = FontWeight.Normal, fontSize = 24.sp, lineHeight = 31.sp),
    headlineSmall = TextStyle(fontFamily = FontFamily.SansSerif, fontWeight = FontWeight.Normal, fontSize = 22.sp, lineHeight = 28.sp),
    titleLarge = TextStyle(fontFamily = FontFamily.SansSerif, fontWeight = FontWeight.Normal, fontSize = 20.sp),
    titleMedium = TextStyle(fontFamily = FontFamily.SansSerif, fontWeight = FontWeight.Normal, fontSize = 16.sp),
    bodyLarge = TextStyle(fontFamily = FontFamily.SansSerif, fontSize = 16.sp, lineHeight = 24.sp),
    bodyMedium = TextStyle(fontFamily = FontFamily.SansSerif, fontSize = 14.sp, lineHeight = 20.sp),
    labelLarge = TextStyle(fontFamily = FontFamily.SansSerif, fontWeight = FontWeight.Normal, fontSize = 14.sp),
)

@Composable
fun SanadTheme(content: @Composable () -> Unit) {
    MaterialTheme(colorScheme = LightColors, typography = SanadTypography,
        shapes=Shapes(extraSmall=RoundedCornerShape(4.dp),small=RoundedCornerShape(5.dp),medium=RoundedCornerShape(6.dp),large=RoundedCornerShape(8.dp)),content = content)
}

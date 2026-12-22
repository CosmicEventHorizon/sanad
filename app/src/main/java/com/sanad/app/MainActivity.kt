package com.sanad.app

import android.os.Bundle
import androidx.activity.enableEdgeToEdge
import androidx.appcompat.app.AppCompatActivity
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.material3.Scaffold
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.sanad.app.presentation.patients.PatientSessionViewModel
import com.sanad.app.presentation.patients.PatientSessionScreen
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.activity.compose.setContent
import androidx.lifecycle.viewmodel.compose.viewModel
import androidx.navigation.NavType
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.rememberNavController
import androidx.navigation.navArgument
import com.sanad.app.presentation.SanadViewModelFactory
import com.sanad.app.presentation.home.HomeScreen
import com.sanad.app.presentation.records.RecordDetailScreen
import com.sanad.app.presentation.records.RecordsScreen
import com.sanad.app.presentation.records.RecordsViewModel
import com.sanad.app.presentation.review.ReviewScreen
import com.sanad.app.presentation.review.ReviewViewModel
import com.sanad.app.presentation.scanning.CameraScreen
import com.sanad.app.presentation.scanning.ProcessingScreen
import com.sanad.app.presentation.scanning.ScanViewModel
import com.sanad.app.presentation.theme.SanadTheme

class MainActivity : AppCompatActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        val factory = SanadViewModelFactory((application as SanadApplication).container)
        setContent { SanadTheme { SanadNavigation(factory) } }
    }
}

@Composable
internal fun SanadNavigation(factory: SanadViewModelFactory, cameraContent: @Composable (()->Unit,(String)->Unit)->Unit = { back,captured -> CameraScreen(back,captured) }) {
    val nav=rememberNavController()
    val patientVm: PatientSessionViewModel=viewModel(factory=factory)
    val patient by patientVm.active.collectAsStateWithLifecycle()
    var pendingImage by remember { mutableStateOf("") }
    var pendingPatient by remember { mutableStateOf<String?>(null) }
    fun patientPage() { nav.navigate("patient") { popUpTo("home");launchSingleTop=true } }
    Scaffold(modifier=Modifier.fillMaxSize().windowInsetsPadding(WindowInsets.safeDrawing)) { padding ->
        NavHost(navController=nav,startDestination="home",modifier=Modifier.padding(padding)) {
            composable("home") {
                HomeScreen(onScan={ patientPage() },onUpload={ patientPage() },onRecords={ nav.navigate("records") })
            }
            composable("patient") {
                PatientSessionScreen(patientVm,onBack={ nav.popBackStack() },
                    onScan={ id -> pendingPatient=id;pendingImage="";nav.navigate("camera") },
                    onUpload={ uri,id -> pendingPatient=id;pendingImage=uri;nav.navigate("processing") },
                    onRecord={ nav.navigate("record/$it") })
            }
            composable("camera") {
                val owner=pendingPatient
                if(owner==null || patient?.id!=owner)LaunchedEffect(patient?.id,owner) { patientPage() }
                else cameraContent({ nav.popBackStack() },{ uri ->
                    if(patientVm.active.value?.id==owner) {
                        pendingImage=uri;nav.navigate("processing") { popUpTo("camera") { inclusive=true } }
                    }
                })
            }
            composable("processing") {
                val owner=pendingPatient
                if(owner==null || patient?.id!=owner || pendingImage.isBlank())LaunchedEffect(patient?.id,owner) { patientPage() }
                else {
                    val vm: ScanViewModel=viewModel(factory=factory)
                    ProcessingScreen(pendingImage,vm,onComplete={ nav.navigate("review") { popUpTo("processing") { inclusive=true } } },onBack={ nav.popBackStack() },patientSessionId=owner)
                }
            }
            composable("review") {
                val vm: ReviewViewModel=viewModel(factory=factory)
                if(patient==null || vm.patientSessionId!=patient?.id)LaunchedEffect(patient?.id) { patientPage() }
                else ReviewScreen(vm,onBack={ nav.popBackStack() },onSaved={
                    pendingImage=""
                    if(!nav.popBackStack("patient",false))patientPage()
                })
            }
            composable("records") {
                val vm: RecordsViewModel=viewModel(factory=factory)
                RecordsScreen(vm,onBack={ nav.popBackStack() },onRecord={ nav.navigate("record/$it") })
            }
            composable("record/{id}",arguments=listOf(navArgument("id") { type=NavType.StringType })) { entry ->
                val vm: RecordsViewModel=viewModel(factory=factory)
                RecordDetailScreen(entry.arguments?.getString("id").orEmpty(),vm) { nav.popBackStack() }
            }
        }
    }
}

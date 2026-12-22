package com.sanad.app.domain.repository
import com.sanad.app.domain.model.PatientSession
interface IPatientSessionStore {
    fun load(): PatientSession?
    fun save(session: PatientSession?)
}

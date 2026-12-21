package com.sanad.app.domain.model

data class Patient(val id: String, val cin: String, val firstName: String? = null, val lastName: String? = null, val dateOfBirth: String? = null) {
    val fullName: String get() = listOfNotNull(firstName, lastName).joinToString(" ").ifBlank { cin }
}

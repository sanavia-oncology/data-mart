# Shared by the in-app modal and the ?embed=creds page, so the two can't drift apart.

creds_fields <- function(cur, orders_value, adc_value = "") {
    ph <- function(k) if (k %in% names(cur)) "already set — leave blank to keep" else ""
    folder <- function(id, label, value) tagList(
        tags$label(label, class = "control-label", `for` = id),
        tags$div(class = "d-flex gap-2 align-items-center",
                 tags$div(style = "flex: 1 1 auto;", textInput(id, NULL, value = value, width = "100%")),
                 tags$div(style = "flex: 0 0 auto; margin-bottom: 15px;",
                          actionButton(paste0(id, "_pick"), "Choose…", class = "btn-outline-secondary"))))
    tagList(
        textInput("cr_test_url", "Test tenant URL",
                  value = creds_get(cur, "BENCHLING_TEST_TENANT_URL"), width = "100%"),
        passwordInput("cr_test_key", "Test API key", placeholder = ph("BENCHLING_TEST_API_KEY"),
                      width = "100%"),
        textInput("cr_prod_url", "Prod tenant URL",
                  value = creds_get(cur, "BENCHLING_PROD_TENANT_URL"), width = "100%"),
        passwordInput("cr_prod_key", "Prod API key",
                      placeholder = ph("BENCHLING_PROD_API_KEY"), width = "100%"),
        tags$hr(),
        # Land in the app env file, not the creds file — they're config, not secrets.
        folder("cr_orders", "Orders folder", orders_value),
        folder("cr_adc_orders", "ADC orders folder (optional)", adc_value)
    )
}

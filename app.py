import streamlit as st
import pandas as pd
import numpy as np
import re
from io import BytesIO

st.set_page_config(page_title="Smart Data Cleaner", page_icon="🧹", layout="wide")

st.title("🧹 Smart Data Error Detector & Cleaner")
st.write(
    "Upload a CSV or Excel file to detect data-quality issues, review suggested fixes, "
    "clean safely, and download your results."
)
st.info(
    "Suspicious values are flagged for review. The app does not silently guess or replace "
    "meaningful data."
)

NUMERIC_HINTS = (
    "age", "score", "mark", "percent", "salary", "amount", "price",
    "quantity", "qty", "year", "count", "height", "weight"
)
CATEGORY_HINTS = ("city", "department", "category", "gender", "status", "country", "grade")

def read_data(uploaded_file):
    uploaded_file.seek(0)
    if uploaded_file.name.lower().endswith(".csv"):
        return pd.read_csv(uploaded_file)
    return pd.read_excel(uploaded_file)

def row_label(index):
    return int(index) + 2 if isinstance(index, (int, np.integer)) else str(index)

def is_numeric_expected(column_name):
    name = str(column_name).strip().lower()
    return any(hint in name for hint in NUMERIC_HINTS)

def detect_issues(df, allowed_categories):
    issues = []
    for col in df.columns:
        series = df[col]
        name = str(col).strip().lower()
        numeric_expected = is_numeric_expected(col)

        # Missing values and text whitespace
        for idx, value in series.items():
            row = row_label(idx)
            if pd.isna(value) or (isinstance(value, str) and not value.strip()):
                issues.append([row, col, value if pd.notna(value) else "", "Missing value",
                               "Fill it if required, otherwise leave it blank."])
                continue

            if isinstance(value, str) and value != value.strip():
                issues.append([row, col, value, "Extra spaces",
                               "Trim spaces at the beginning/end."])

        # Wrong data types in columns that should contain numbers
        if numeric_expected:
            converted = pd.to_numeric(series, errors="coerce")
            for idx, value in series.items():
                if pd.notna(value) and str(value).strip() and pd.isna(converted.loc[idx]):
                    issues.append([row_label(idx), col, value, "Wrong data type",
                                   "This column appears numeric; enter a valid number."])

            # Semantic range checks for common fields
            for idx, value in converted.items():
                if pd.isna(value):
                    continue
                if "age" in name and not (0 <= value <= 120):
                    issues.append([row_label(idx), col, value, "Invalid age",
                                   "Review age; expected a value from 0 to 120."])
                elif any(x in name for x in ("score", "mark", "percent")) and not (0 <= value <= 100):
                    issues.append([row_label(idx), col, value, "Invalid score/range",
                                   "Review value; expected a value from 0 to 100."])
                elif value < 0 and not any(x in name for x in ("balance", "profit", "temperature")):
                    issues.append([row_label(idx), col, value, "Negative number",
                                   "Confirm whether negative values are allowed."])

            # Outlier detection with IQR (only when enough valid numeric observations)
            valid = converted.dropna()
            if len(valid) >= 8:
                q1, q3 = valid.quantile([0.25, 0.75])
                iqr = q3 - q1
                if iqr > 0:
                    lower, upper = q1 - 1.5 * iqr, q3 + 1.5 * iqr
                    for idx, value in converted.items():
                        if pd.notna(value) and (value < lower or value > upper):
                            issues.append([row_label(idx), col, value, "Statistical outlier",
                                           f"Outside the IQR range ({lower:.2f} to {upper:.2f}); review it."])

        # Email and date checks based on column names
        if "email" in name:
            for idx, value in series.items():
                if pd.notna(value) and str(value).strip() and not re.match(
                    r"^[^\s@]+@[^\s@]+\.[^\s@]+$", str(value).strip()
                ):
                    issues.append([row_label(idx), col, value, "Possible invalid email",
                                   "Check the email format."])

        if any(token in name for token in ("date", "dob", "birth")):
            parsed = pd.to_datetime(series, errors="coerce", dayfirst=True)
            for idx, value in series.items():
                if pd.notna(value) and str(value).strip() and pd.isna(parsed.loc[idx]):
                    issues.append([row_label(idx), col, value, "Unrecognized date",
                                   "Use a valid date such as YYYY-MM-DD."])

        # User-defined category validation
        if col in allowed_categories and any(v.strip() for v in allowed_categories[col]):
            allowed = {v.strip().casefold() for v in allowed_categories[col] if v.strip()}
            for idx, value in series.items():
                if pd.isna(value) or not str(value).strip():
                    continue
                if str(value).strip().casefold() not in allowed:
                    issues.append([row_label(idx), col, value, "Unexpected category",
                                   "Not in the allowed categories you supplied."])

    # Exact duplicate records
    for idx in df.index[df.duplicated(keep="first")]:
        issues.append([row_label(idx), "ALL COLUMNS", "Duplicate row",
                       "Duplicate record", "Review whether this repeated row should be removed."])

    return pd.DataFrame(
        issues, columns=["Row", "Column", "Value", "Problem", "Suggested action"]
    )

def to_excel_bytes(dataframe):
    output = BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        dataframe.to_excel(writer, index=False, sheet_name="Cleaned_Data")
    return output.getvalue()

uploaded = st.file_uploader("Upload CSV or Excel", type=["csv", "xlsx", "xls"])

if uploaded:
    try:
        original = read_data(uploaded)
        if original.empty:
            st.warning("The uploaded file has column headers but no data rows.")
            st.stop()

        st.success(f"Loaded {len(original)} rows and {len(original.columns)} columns.")
        st.subheader("1. Dataset preview")
        st.dataframe(original.head(20), use_container_width=True)

        # Let the user define accepted values for categorical columns.
        st.subheader("2. Category validation rules")
        st.caption(
            "For columns such as City, Department, Gender or Status, enter the accepted "
            "values separated by commas. Leave blank to skip category validation."
        )
        allowed_categories = {}
        likely_categories = [
            col for col in original.columns
            if any(hint in str(col).lower() for hint in CATEGORY_HINTS)
            or (original[col].dtype == "object" and original[col].nunique(dropna=True) <= 30)
        ]
        if likely_categories:
            for col in likely_categories:
                default_values = ""
                allowed_categories[col] = st.text_input(
                    f"Allowed values for {col}", value=default_values,
                    placeholder="Example: IT, HR, Sales, Finance"
                ).split(",")
        else:
            st.caption("No likely category columns found.")

        report = detect_issues(original, allowed_categories)

        st.subheader("3. Error report")
        m1, m2, m3 = st.columns(3)
        m1.metric("Rows", len(original))
        m2.metric("Columns", len(original.columns))
        m3.metric("Issues found", len(report))

        if report.empty:
            st.success("No issues found using the selected validation rules.")
        else:
            st.dataframe(report, use_container_width=True)
            st.download_button(
                "Download error report CSV",
                report.to_csv(index=False).encode("utf-8-sig"),
                "error_report.csv", "text/csv"
            )

        st.subheader("4. Safe cleaning options")
        cleaned = original.copy()
        trim = st.checkbox("Trim extra spaces in text columns", value=True)
        if trim:
            text_columns = cleaned.select_dtypes(include=["object", "string"]).columns
            for col in text_columns:
                cleaned[col] = cleaned[col].map(
                    lambda value: value.strip() if isinstance(value, str) else value
                )

        standardize_case = st.checkbox(
            "Standardize category capitalization (Title Case)", value=False
        )
        if standardize_case:
            for col in likely_categories:
                cleaned[col] = cleaned[col].map(
                    lambda value: value.strip().title()
                    if isinstance(value, str) else value
                )

        remove_duplicates = st.checkbox("Remove exact duplicate rows", value=False)
        if remove_duplicates:
            cleaned = cleaned.drop_duplicates().reset_index(drop=True)

        after_report = detect_issues(cleaned, allowed_categories)

        st.subheader("5. Cleaning summary")
        changed_cells = int(
            (original.astype("string").fillna("<NA>") !=
             cleaned.reindex(original.index).astype("string").fillna("<NA>"))
            .sum().sum()
        ) if len(cleaned) == len(original) else 0
        removed_rows = len(original) - len(cleaned)

        s1, s2, s3, s4 = st.columns(4)
        s1.metric("Issues before", len(report))
        s2.metric("Issues after", len(after_report))
        s3.metric("Rows removed", removed_rows)
        s4.metric("Cells changed", changed_cells)

        if len(after_report) <= len(report):
            st.success("Cleaning preview generated. Review the result before downloading.")
        else:
            st.warning("The selected cleaning options increased the number of flagged issues.")

        st.subheader("Cleaned dataset preview")
        st.dataframe(cleaned.head(20), use_container_width=True)
        left, right = st.columns(2)
        left.download_button(
            "Download cleaned CSV",
            cleaned.to_csv(index=False).encode("utf-8-sig"),
            "cleaned_dataset.csv", "text/csv", use_container_width=True
        )
        right.download_button(
            "Download cleaned Excel",
            to_excel_bytes(cleaned), "cleaned_dataset.xlsx",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True
        )

        st.caption(
            "Note: Invalid values, type errors and outliers are flagged for human review; "
            "they are not automatically deleted or replaced."
        )

    except Exception as error:
        st.error(f"Could not process this file: {error}")
else:
    st.markdown(
        """
        ### Steps
        1. Upload a CSV or Excel file.
        2. Review detected data-quality issues.
        3. Add allowed category values if needed.
        4. Select safe cleaning options.
        5. Compare the cleaning summary.
        6. Download the error report and cleaned file.
        """
            )
    import streamlit as st
import pandas as pd
import numpy as np
import re
from io import BytesIO

st.set_page_config(page_title="Smart Data Cleaner", page_icon="🧹", layout="wide")
st.title("🧹 Smart Data Error Detector & Cleaner")
st.write("Upload a CSV or Excel file to find common data-quality problems, review them, and download a cleaned copy.")
st.info("This version detects common issues. Meaning-based errors need rules or context from the user; suspicious values are flagged for review, not silently changed.")

file = st.file_uploader("Upload CSV or Excel", type=["csv", "xlsx", "xls"])

def read_data(f):
    return pd.read_csv(f) if f.name.lower().endswith(".csv") else pd.read_excel(f)

def detect(df):
    issues = []
    for col in df.columns:
        s = df[col]
        name = str(col).lower()
        sample = s.dropna().astype(str).head(30)
        email_col = "email" in name or (len(sample) and sample.str.contains("@", regex=False).mean() > .5)
        phone_col = any(x in name for x in ["phone", "mobile", "contact", "telephone"])
        date_col = any(x in name for x in ["date", "time", "dob", "birth"])
        for idx, val in s.items():
            row = int(idx) + 2 if isinstance(idx, (int, np.integer)) else str(idx)
            if pd.isna(val):
                issues.append([row, col, "", "Missing value", "Fill it if required; otherwise leave blank."])
                continue
            if isinstance(val, str) and val != val.strip():
                issues.append([row, col, val, "Extra spaces", "Trim spaces at the beginning/end."])
            if email_col and not re.match(r"^[^\s@]+@[^\s@]+\.[^\s@]+$", str(val).strip()):
                issues.append([row, col, val, "Possible invalid email", "Check the email spelling and format."])
            if phone_col:
                digits = re.sub(r"\D", "", str(val))
                if not 7 <= len(digits) <= 15:
                    issues.append([row, col, val, "Possible invalid phone", "Check country code and number length."])
            if date_col and pd.isna(pd.to_datetime(val, errors="coerce", dayfirst=True)):
                issues.append([row, col, val, "Unrecognized date", "Use a valid date such as YYYY-MM-DD."])
            if pd.api.types.is_numeric_dtype(s):
                try:
                    if float(val) < 0:
                        issues.append([row, col, val, "Negative number (review)", "Confirm whether negative values are allowed."])
                except Exception:
                    pass

    for idx in df.index[df.duplicated(keep="first")]:
        row = int(idx) + 2 if isinstance(idx, (int, np.integer)) else str(idx)
        issues.append([row, "ALL COLUMNS", "Duplicate row", "Duplicate record", "Check whether this repeated row should be removed."])

    for col in df.select_dtypes(include="number").columns:
        vals = df[col].dropna()
        if len(vals) >= 5:
            q1, q3 = vals.quantile([.25, .75])
            iqr = q3 - q1
            if iqr:
                lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
                for idx, val in df[col].items():
                    if pd.notna(val) and (val < lo or val > hi):
                        row = int(idx) + 2 if isinstance(idx, (int, np.integer)) else str(idx)
                        issues.append([row, col, val, "Unusual numeric value (review)", "Verify this value; it may be valid."])
    return pd.DataFrame(issues, columns=["Row", "Column", "Value", "Problem", "Suggested action"])

def excel_bytes(df):
    out = BytesIO()
    with pd.ExcelWriter(out, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Cleaned_Data")
    return out.getvalue()

if file:
    try:
        data = read_data(file)
        st.success(f"Loaded {len(data)} rows and {len(data.columns)} columns.")
        st.subheader("Dataset preview")
        st.dataframe(data.head(20), use_container_width=True)

        report = detect(data)
        st.subheader("Error report")
        a, b, c = st.columns(3)
        a.metric("Rows", len(data))
        b.metric("Columns", len(data.columns))
        c.metric("Issues found", len(report))
        if report.empty:
            st.success("No common issues detected.")
        else:
            st.dataframe(report, use_container_width=True)
            st.download_button("Download error report CSV", report.to_csv(index=False).encode("utf-8-sig"),
                               "error_report.csv", "text/csv")

        st.subheader("Clean dataset")
        cleaned = data.copy()
        trim = st.checkbox("Trim extra spaces in text columns", value=True)
        if trim:
            for col in cleaned.select_dtypes(include="object").columns:
                cleaned[col] = cleaned[col].map(lambda x: x.strip() if isinstance(x, str) else x)
        dedupe = st.checkbox("Remove exact duplicate rows", value=False)
        if dedupe:
            cleaned = cleaned.drop_duplicates()
        st.caption("Other values are not automatically guessed or deleted. Review the report before correcting them.")
        st.dataframe(cleaned.head(20), use_container_width=True)
        x, y = st.columns(2)
        x.download_button("Download cleaned CSV", cleaned.to_csv(index=False).encode("utf-8-sig"),
                          "cleaned_dataset.csv", "text/csv", use_container_width=True)
        y.download_button("Download cleaned Excel", excel_bytes(cleaned), "cleaned_dataset.xlsx",
                          "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                          use_container_width=True)
    except Exception as err:
        st.error(f"Could not read this file: {err}")
else:
    st.markdown("### Steps")
    st.markdown("1. Upload a CSV or Excel file.\\n2. Review each detected issue.\\n3. Select safe cleaning options.\\n4. Download the report and cleaned file.")

const { createApp } = Vue;

const app = createApp({
    data() {
        return {
            user: null,
            message: "",
            messageType: "success",
            busy: false,
            dashboard: null,
            activeTab: "exams",
            searchText: "",
            showRegister: false,
            showCourseForm: false,
            showExamForm: false,
            courses: [],
            exams: [],
            slots: [],
            adminSlots: [],
            examinerExams: [],
            bookings: [],
            studentBookings: [],
            results: [],
            examiners: [],
            students: [],
            assignments: [],
            notifications: [],
            rubrics: [],
            selectedExamId: null,
            exportStatus: "",
            exportTaskId: null,
            exportLoading: false,

            loginForm: {
                email: "",
                password: ""
            },

            registerForm: {
                name: "",
                email: "",
                password: ""
            },

            courseForm: {
                code: "",
                name: "",
                description: ""
            },

            examForm: {
                course_id: "",
                name: "",
                exam_type: "Theory",
                duration: 60,
                max_marks: 100
            },

            examinerForm: {
                name: "",
                email: "",
                password: "",
                department: ""
            },

            slotForm: {
                examination_id: "",
                date: "",
                start_time: "",
                end_time: "",
                capacity: 1
            },

            assignmentForm: {
                examination_id: "",
                examiner_id: ""
            },

            rubricForm: {
                examination_id: "",
                criterion: "",
                max_marks: 0,
                description: ""
            },

            rescheduleForm: {
                slot_id: "",
                date: "",
                start_time: "",
                end_time: ""
            },

            reassignForm: {
                slot_id: "",
                examiner_id: ""
            },

            notificationForm: {
                title: "",
                message: "",
                notification_type: "General",
                recipient_role: "all"
            }
        };
    },

    computed: {
        selectedRubricExam() {
            return this.exams.find(
                exam => Number(exam.id) ===
                    Number(this.rubricForm.examination_id)
            ) || null;
        },

        totalRubricMarks() {
            return this.rubrics.reduce(
                (total, rubric) =>
                    total + Number(rubric.max_marks || 0),
                0
            );
        }
    },

    async mounted() {
        await this.checkLogin();
    },

    methods: {
        matchesSearch(item) {
            return !this.searchText ||
                JSON.stringify(item)
                    .toLowerCase()
                    .includes(this.searchText.toLowerCase());
        },

        showMessage(message, type = "success") {
            this.message = message;
            this.messageType = type;
        },

        async api(url, options = {}) {
            const headers = { ...options.headers };

            if (options.body && !headers["Content-Type"]) {
                headers["Content-Type"] = "application/json";
            }

            const response = await fetch(url, {
                ...options,
                credentials: "same-origin",
                headers
            });

            const raw = await response.text();
            let result = {};

            try {
                result = raw ? JSON.parse(raw) : {};
            } catch {
                throw new Error(
                    `Invalid server response (${response.status}). Check Flask terminal.`
                );
            }

            if (!response.ok) {
                throw new Error(
                    result.error || `Request failed (${response.status})`
                );
            }

            return result;
        },

        async runAction(action) {
            this.busy = true;

            try {
                await action();
            } catch (error) {
                console.error(error);
                this.showMessage(error.message, "error");
            } finally {
                this.busy = false;
            }
        },

        async checkLogin() {
            try {
                this.user = await this.api("/api/auth/me");
                await this.loadDashboard();
            } catch {
                this.user = null;
            }
        },

        async login() {
            await this.runAction(async () => {
                await this.api("/api/auth/login", {
                    method: "POST",
                    body: JSON.stringify(this.loginForm)
                });

                this.user = await this.api("/api/auth/me");
                await this.loadDashboard();

                this.showMessage("Login successful");
            });
        },

        async register() {
            await this.runAction(async () => {
                await this.api("/api/auth/register", {
                    method: "POST",
                    body: JSON.stringify(this.registerForm)
                });

                this.registerForm = {
                    name: "",
                    email: "",
                    password: ""
                };

                this.showRegister = false;

                this.showMessage(
                    "Registration successful. Please login."
                );
            });
        },

        async logout() {
            await this.runAction(async () => {
                await this.api("/api/auth/logout", {
                    method: "POST"
                });

                this.user = null;
                this.dashboard = null;
                this.courses = [];
                this.exams = [];
                this.slots = [];
                this.adminSlots = [];
                this.examinerExams = [];
                this.bookings = [];
                this.studentBookings = [];
                this.results = [];
                this.examiners = [];
                this.students = [];
                this.assignments = [];
                this.notifications = [];
                this.rubrics = [];
                this.selectedExamId = null;
                this.exportStatus = "";
                this.exportTaskId = null;
                this.exportLoading = false;
                this.activeTab = "exams";

                this.showMessage("Logged out successfully");
            });
        },

        async loadDashboard() {
            if (!this.user) return;

            if (this.user.role === "admin") {
                const values = await Promise.all([
                    this.api("/api/admin/dashboard"),
                    this.api("/api/admin/courses"),
                    this.api("/api/admin/examinations"),
                    this.api("/api/admin/examiners"),
                    this.api("/api/admin/assignments"),
                    this.api("/api/admin/bookings"),
                    this.api("/api/admin/slots"),
                    this.api("/api/admin/notifications")
                ]);

                [
                    this.dashboard,
                    this.courses,
                    this.exams,
                    this.examiners,
                    this.assignments,
                    this.bookings,
                    this.adminSlots,
                    this.notifications
                ] = values;

                this.activeTab = "exams";

            } else if (this.user.role === "student") {
                const values = await Promise.all([
                    this.api("/api/student/dashboard"),
                    this.api("/api/student/examinations"),
                    this.api("/api/student/bookings"),
                    this.api("/api/student/results")
                ]);

                [
                    this.dashboard,
                    this.exams,
                    this.studentBookings,
                    this.results
                ] = values;

                this.activeTab = "studentExams";

            } else if (this.user.role === "examiner") {
                const values = await Promise.all([
                    this.api("/api/examiner/dashboard"),
                    this.api("/api/examiner/slots"),
                    this.api("/api/examiner/examinations"),
                    this.api("/api/examiner/bookings")
                ]);

                [
                    this.dashboard,
                    this.slots,
                    this.examinerExams,
                    this.bookings
                ] = values;

                this.exams = this.examinerExams;

                this.prepareExaminerBookings();
                this.activeTab = "slots";
            }
        },

        prepareExaminerBookings() {
            this.bookings = this.bookings.map(booking => {
                const alreadyEvaluated = [
                    "Submitted",
                    "Published"
                ].includes(booking.evaluation_status);

                return {
                    ...booking,

                    criterion_inputs: Object.fromEntries(
                        (booking.rubrics || []).map(rubric => [
                            rubric.id,
                            rubric.marks_awarded ?? ""
                        ])
                    ),

                    remarks: booking.remarks || "",
                    total_marks: booking.total_marks ?? null,
                    evaluation_locked: alreadyEvaluated
                };
            });
        },

        async loadStudents() {
            await this.runAction(async () => {
                this.students = await this.api(
                    "/api/admin/students"
                );

                this.activeTab = "students";
            });
        },

        async refreshStudentData() {
            await this.runAction(async () => {
                const values = await Promise.all([
                    this.api("/api/student/dashboard"),
                    this.api("/api/student/examinations"),
                    this.api("/api/student/bookings"),
                    this.api("/api/student/results")
                ]);

                [
                    this.dashboard,
                    this.exams,
                    this.studentBookings,
                    this.results
                ] = values;

                if (this.selectedExamId !== null) {
                    this.slots = await this.api(
                        `/api/student/slots/${this.selectedExamId}`
                    );
                }

                this.showMessage("Student information refreshed");
            });
        },

        async cancelBooking(bookingId) {
            await this.runAction(async () => {
                await this.api(
                    `/api/student/cancel/${bookingId}`,
                    { method: "POST" }
                );

                await this.loadDashboard();

                this.showMessage("Booking cancelled successfully");
            });
        },

        async createCourse() {
            await this.runAction(async () => {
                await this.api("/api/admin/courses", {
                    method: "POST",
                    body: JSON.stringify(this.courseForm)
                });

                this.courseForm = {
                    code: "",
                    name: "",
                    description: ""
                };

                this.showCourseForm = false;

                await this.loadDashboard();

                this.activeTab = "courses";

                this.showMessage("Course created successfully");
            });
        },

        async createExam() {
            await this.createExamination();
        },

        async createExamination() {
            await this.runAction(async () => {
                if (!this.examForm.course_id) {
                    throw new Error("Please select a course");
                }

                const payload = {
                    ...this.examForm,
                    course_id: Number(this.examForm.course_id),
                    duration: Number(this.examForm.duration),
                    max_marks: Number(this.examForm.max_marks)
                };

                await this.api("/api/admin/examinations", {
                    method: "POST",
                    body: JSON.stringify(payload)
                });

                this.examForm = {
                    course_id: "",
                    name: "",
                    exam_type: "Theory",
                    duration: 60,
                    max_marks: 100
                };

                this.showExamForm = false;

                await this.loadDashboard();

                this.activeTab = "exams";

                this.showMessage(
                    "Examination created successfully"
                );
            });
        },

        async updateExamStatus(examId, status) {
            await this.runAction(async () => {
                await this.api(
                    `/api/admin/examinations/${examId}/status`,
                    {
                        method: "PUT",
                        body: JSON.stringify({ status })
                    }
                );

                await this.loadDashboard();

                this.activeTab = "exams";

                this.showMessage(
                    `Examination status changed to ${status}`
                );
            });
        },        async createExaminer() {
            await this.runAction(async () => {
                await this.api("/api/admin/examiners", {
                    method: "POST",
                    body: JSON.stringify(this.examinerForm)
                });

                this.examinerForm = {
                    name: "",
                    email: "",
                    password: "",
                    department: ""
                };

                await this.loadDashboard();

                this.activeTab = "examiners";

                this.showMessage(
                    "Examiner account created successfully"
                );
            });
        },

        async loadExaminers() {
            await this.runAction(async () => {
                this.examiners = await this.api(
                    "/api/admin/examiners"
                );
            });
        },

        async loadAssignments() {
            await this.runAction(async () => {
                const values = await Promise.all([
                    this.api("/api/admin/assignments"),
                    this.api("/api/admin/examiners"),
                    this.api("/api/admin/examinations")
                ]);

                [
                    this.assignments,
                    this.examiners,
                    this.exams
                ] = values;
            });
        },

        async createAssignment() {
            await this.runAction(async () => {
                if (
                    !this.assignmentForm.examination_id ||
                    !this.assignmentForm.examiner_id
                ) {
                    throw new Error(
                        "Select an examination and examiner"
                    );
                }

                await this.api("/api/admin/assignments", {
                    method: "POST",
                    body: JSON.stringify({
                        examination_id: Number(
                            this.assignmentForm.examination_id
                        ),
                        examiner_id: Number(
                            this.assignmentForm.examiner_id
                        )
                    })
                });

                this.assignmentForm = {
                    examination_id: "",
                    examiner_id: ""
                };

                await this.loadAssignments();

                this.activeTab = "assignments";

                this.showMessage(
                    "Examiner assigned successfully"
                );
            });
        },

        async deleteAssignment(id) {
            if (!window.confirm(
                "Are you sure you want to remove this assignment?"
            )) return;

            await this.runAction(async () => {
                await this.api(
                    `/api/admin/assignments/${id}`,
                    { method: "DELETE" }
                );

                await this.loadAssignments();

                this.showMessage("Assignment removed successfully");
            });
        },

        // Open the Admin Slots page immediately.
        async loadAdminSlots() {
            this.activeTab = "adminSlots";

            await this.runAction(async () => {
                const values = await Promise.all([
                    this.api("/api/admin/slots"),
                    this.api("/api/admin/examiners")
                ]);

                [this.adminSlots, this.examiners] = values;
            });
        },

        async loadBookings() {
            await this.runAction(async () => {
                if (this.user.role === "admin") {
                    this.bookings = await this.api(
                        "/api/admin/bookings"
                    );

                    this.activeTab = "adminBookings";

                } else {
                    this.bookings = await this.api(
                        "/api/examiner/bookings"
                    );

                    this.prepareExaminerBookings();

                    this.activeTab = "bookings";
                }
            });
        },

        async createSlot() {
            await this.runAction(async () => {
                if (!this.slotForm.examination_id) {
                    throw new Error(
                        "Please select an examination"
                    );
                }

                if (
                    !this.slotForm.date ||
                    !this.slotForm.start_time ||
                    !this.slotForm.end_time
                ) {
                    throw new Error(
                        "Please complete all slot details"
                    );
                }

                if (
                    this.slotForm.end_time <=
                    this.slotForm.start_time
                ) {
                    throw new Error(
                        "End time must be later than start time"
                    );
                }

                const payload = {
                    ...this.slotForm,
                    examination_id: Number(
                        this.slotForm.examination_id
                    ),
                    capacity: Number(this.slotForm.capacity)
                };

                await this.api("/api/examiner/slots", {
                    method: "POST",
                    body: JSON.stringify(payload)
                });

                this.slotForm = {
                    examination_id: "",
                    date: "",
                    start_time: "",
                    end_time: "",
                    capacity: 1
                };

                await this.loadDashboard();

                this.activeTab = "slots";

                this.showMessage(
                    "Examination slot created successfully"
                );
            });
        },

        async loadSlots(examId) {
            await this.runAction(async () => {
                this.selectedExamId = examId;

                this.slots = await this.api(
                    `/api/student/slots/${examId}`
                );
            });
        },

        async bookSlot(slotId) {
            await this.runAction(async () => {
                await this.api(
                    `/api/student/book/${slotId}`,
                    { method: "POST" }
                );

                await this.loadDashboard();

                this.activeTab = "studentExams";

                if (this.selectedExamId !== null) {
                    this.slots = await this.api(
                        `/api/student/slots/${this.selectedExamId}`
                    );
                }

                this.showMessage("Slot booked successfully");
            });
        },        async loadRubrics() {
            this.activeTab = "rubrics";

            const examId = this.rubricForm.examination_id;

            if (!examId) {
                this.rubrics = [];
                return;
            }

            await this.runAction(async () => {
                this.rubrics = await this.api(
                    `/api/admin/examinations/${examId}/rubrics`
                );

                this.activeTab = "rubrics";
            });
        },

        async createRubric() {
            await this.runAction(async () => {
                const examId = this.rubricForm.examination_id;

                if (!examId) {
                    throw new Error("Select an examination");
                }

                const marks = Number(
                    this.rubricForm.max_marks
                );

                if (!Number.isFinite(marks) || marks <= 0) {
                    throw new Error(
                        "Maximum marks must be greater than zero"
                    );
                }

                if (
                    this.totalRubricMarks + marks >
                    Number(this.selectedRubricExam.max_marks)
                ) {
                    throw new Error(
                        "Total criterion marks cannot exceed examination maximum marks"
                    );
                }

                await this.api(
                    `/api/admin/examinations/${examId}/rubrics`,
                    {
                        method: "POST",
                        body: JSON.stringify({
                            criterion: this.rubricForm.criterion.trim(),
                            max_marks: marks,
                            description: this.rubricForm.description
                        })
                    }
                );

                this.rubricForm.criterion = "";
                this.rubricForm.max_marks = 0;
                this.rubricForm.description = "";

                this.rubrics = await this.api(
                    `/api/admin/examinations/${examId}/rubrics`
                );

                this.showMessage(
                    "Evaluation criterion added successfully"
                );
            });
        },

        calculateBookingTotal(booking) {
            if (
                ["Submitted", "Published"].includes(
                    booking.evaluation_status
                )
            ) {
                return Number(booking.total_marks || 0);
            }

            return (booking.rubrics || []).reduce(
                (sum, rubric) => {
                    const raw =
                        booking.criterion_inputs?.[rubric.id];

                    const value =
                        raw === "" ||
                        raw === null ||
                        raw === undefined
                            ? 0
                            : Number(raw);

                    return sum + (
                        Number.isFinite(value) ? value : 0
                    );
                },
                0
            );
        },

        async evaluateStudent(booking) {
            await this.runAction(async () => {
                if (
                    !booking.rubrics ||
                    !booking.rubrics.length
                ) {
                    throw new Error(
                        "Admin must define rubric criteria before evaluation"
                    );
                }

                if (
                    ["Submitted", "Published"].includes(
                        booking.evaluation_status
                    )
                ) {
                    throw new Error(
                        "This evaluation has already been submitted"
                    );
                }

                const criterionMarks = booking.rubrics.map(
                    rubric => {
                        const raw =
                            booking.criterion_inputs[rubric.id];

                        if (
                            raw === "" ||
                            raw === null ||
                            raw === undefined
                        ) {
                            throw new Error(
                                `Enter marks for ${rubric.criterion}`
                            );
                        }

                        const marks = Number(raw);

                        if (
                            !Number.isFinite(marks) ||
                            marks < 0 ||
                            marks > Number(rubric.max_marks)
                        ) {
                            throw new Error(
                                `Marks for ${rubric.criterion} must be between 0 and ${rubric.max_marks}`
                            );
                        }

                        return {
                            rubric_id: Number(rubric.id),
                            marks_awarded: marks
                        };
                    }
                );

                const total = criterionMarks.reduce(
                    (sum, item) =>
                        sum + item.marks_awarded,
                    0
                );

                if (total > Number(booking.max_marks)) {
                    throw new Error(
                        `Total marks cannot exceed ${booking.max_marks}`
                    );
                }

                await this.api(
                    `/api/examiner/evaluate/${booking.booking_id}`,
                    {
                        method: "POST",
                        body: JSON.stringify({
                            criterion_marks: criterionMarks,
                            remarks: booking.remarks || ""
                        })
                    }
                );

                this.bookings = await this.api(
                    "/api/examiner/bookings"
                );

                this.prepareExaminerBookings();

                this.activeTab = "bookings";

                this.showMessage(
                    "Criterion-wise evaluation submitted successfully"
                );
            });
        },

        async exportHistory() {
            await this.runAction(async () => {
                this.exportLoading = true;
                this.exportStatus = "Starting CSV export...";

                try {
                    const started = await this.api(
                        "/api/student/export",
                        { method: "POST" }
                    );

                    if (!started.task_id) {
                        throw new Error(
                            "Export task was not created by the server"
                        );
                    }

                    this.exportTaskId = started.task_id;

                    this.exportStatus =
                        "Export is processing. Please wait...";

                    for (let attempt = 0; attempt < 60; attempt++) {
                        await new Promise(
                            resolve => setTimeout(resolve, 2000)
                        );

                        const status = await this.api(
                            `/api/student/export/status/${this.exportTaskId}`
                        );

                        if (
                            status.status === "completed" &&
                            status.download_url
                        ) {
                            this.exportStatus =
                                "Export completed. Your download is starting...";

                            window.location.href =
                                status.download_url;

                            this.showMessage(
                                "CSV export completed successfully"
                            );

                            return;
                        }

                        if (status.status === "failed") {
                            throw new Error(
                                "CSV export failed. Please try again."
                            );
                        }

                        this.exportStatus =
                            `Export processing: ${status.status || "pending"}...`;
                    }

                    throw new Error(
                        "Export is taking too long. Check that Celery worker and Redis are running."
                    );

                } finally {
                    this.exportLoading = false;
                }
            });
        },

        async loadResults() {
            await this.runAction(async () => {
                this.results = await this.api(
                    "/api/student/results"
                );

                this.activeTab = "results";
            });
        },

        async publishResult(bookingId) {
            await this.runAction(async () => {
                await this.api(
                    `/api/admin/results/${bookingId}/publish`,
                    { method: "PUT" }
                );

                this.bookings = await this.api(
                    "/api/admin/bookings"
                );

                this.activeTab = "adminBookings";

                this.showMessage(
                    "Result published successfully"
                );
            });
        },

        async rescheduleSlot() {
            await this.runAction(async () => {
                const form = this.rescheduleForm;

                if (
                    !form.slot_id ||
                    !form.date ||
                    !form.start_time ||
                    !form.end_time
                ) {
                    throw new Error(
                        "Enter slot ID, date, start time and end time"
                    );
                }

                if (form.end_time <= form.start_time) {
                    throw new Error(
                        "End time must be later than start time"
                    );
                }

                await this.api(
                    `/api/admin/slots/${form.slot_id}/reschedule`,
                    {
                        method: "PUT",
                        body: JSON.stringify({
                            date: form.date,
                            start_time: form.start_time,
                            end_time: form.end_time
                        })
                    }
                );

                this.rescheduleForm = {
                    slot_id: "",
                    date: "",
                    start_time: "",
                    end_time: ""
                };

                await this.loadAdminSlots();

                this.showMessage(
                    "Slot rescheduled successfully"
                );
            });
        },

        async reassignSlot() {
            await this.runAction(async () => {
                if (
                    !this.reassignForm.slot_id ||
                    !this.reassignForm.examiner_id
                ) {
                    throw new Error(
                        "Enter slot ID and select an examiner"
                    );
                }

                await this.api(
                    `/api/admin/slots/${this.reassignForm.slot_id}/reassign`,
                    {
                        method: "PUT",
                        body: JSON.stringify({
                            examiner_id: Number(
                                this.reassignForm.examiner_id
                            )
                        })
                    }
                );

                this.reassignForm = {
                    slot_id: "",
                    examiner_id: ""
                };

                await this.loadAdminSlots();

                this.showMessage(
                    "Slot reassigned successfully"
                );
            });
        },        async loadNotifications() {
            await this.runAction(async () => {
                this.notifications = await this.api(
                    "/api/admin/notifications"
                );

                this.activeTab = "notifications";
            });
        },

        async sendNotification() {
            await this.runAction(async () => {
                const title =
                    this.notificationForm.title.trim();

                const message =
                    this.notificationForm.message.trim();

                if (!title || !message) {
                    throw new Error(
                        "Enter notification title and message"
                    );
                }

                const payload = {
                    title,
                    message,
                    notification_type:
                        this.notificationForm.notification_type,
                    recipient_role:
                        this.notificationForm.recipient_role
                };

                const result = await this.api(
                    "/api/admin/notifications",
                    {
                        method: "POST",
                        body: JSON.stringify(payload)
                    }
                );

                this.notificationForm = {
                    title: "",
                    message: "",
                    notification_type: "General",
                    recipient_role: "all"
                };

                this.notifications = await this.api(
                    "/api/admin/notifications"
                );

                this.showMessage(
                    result.message ||
                    "Notification sent successfully"
                );
            });
        },

        async markNotificationRead(id) {
            await this.runAction(async () => {
                await this.api(
                    `/api/admin/notifications/${id}/read`,
                    { method: "PUT" }
                );

                this.notifications = await this.api(
                    "/api/admin/notifications"
                );

                this.showMessage(
                    "Notification marked as read"
                );
            });
        },

        async deleteNotification(id) {
            if (!window.confirm("Delete this notification?")) {
                return;
            }

            await this.runAction(async () => {
                await this.api(
                    `/api/admin/notifications/${id}`,
                    { method: "DELETE" }
                );

                this.notifications = await this.api(
                    "/api/admin/notifications"
                );

                this.showMessage(
                    "Notification deleted successfully"
                );
            });
        }
    }
});

app.config.compilerOptions = {
    delimiters: ["[[", "]]"]
};

app.mount("#app");
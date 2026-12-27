from .models import AcademicYear, ClassGroup, Subject, SubjectOffering


SUBJECTS_BY_GRADE_AND_STREAM = {
    (9, ClassGroup.Stream.GENERAL): ("Maths", "Science", "Social Science", "English"),
    (10, ClassGroup.Stream.GENERAL): ("Maths", "Science", "Social Science", "English"),
    (11, ClassGroup.Stream.SCIENCE): ("Physics", "Chemistry", "Maths", "Biology"),
    (12, ClassGroup.Stream.SCIENCE): ("Physics", "Chemistry", "Maths", "Biology"),
    (11, ClassGroup.Stream.COMMERCE): ("Acc", "Stat", "Eco", "BA"),
    (12, ClassGroup.Stream.COMMERCE): ("Acc", "Stat", "Eco", "BA"),
}


def create_default_subject_offerings(class_group):
    subjects = SUBJECTS_BY_GRADE_AND_STREAM.get(
        (class_group.grade, class_group.stream), ()
    )
    for subject_name in subjects:
        subject, _ = Subject.objects.get_or_create(name=subject_name)
        SubjectOffering.objects.get_or_create(
            class_group=class_group,
            subject=subject,
        )


def create_default_academic_groups(academic_year: AcademicYear):
    groups = []
    for grade in (9, 10):
        for medium in ClassGroup.Medium.values:
            groups.append((grade, medium, ClassGroup.Stream.GENERAL))
    for grade in (11, 12):
        for medium in ClassGroup.Medium.values:
            groups.extend(
                (
                    (grade, medium, ClassGroup.Stream.SCIENCE),
                    (grade, medium, ClassGroup.Stream.COMMERCE),
                )
            )

    for grade, medium, stream in groups:
        class_group, _ = ClassGroup.objects.get_or_create(
            academic_year=academic_year,
            grade=grade,
            medium=medium,
            stream=stream,
            section="A",
        )
        create_default_subject_offerings(class_group)
